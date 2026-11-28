from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from unslouch_daemon.activity import ActivityAnalyzer, DetectedObject, PoseGestures
from unslouch_daemon.coach import StretchCoach, extract_coach_signals
from unslouch_daemon.main import create_app
from unslouch_daemon.personality import PersonalityEngine
from unslouch_daemon.posture import PoseMetrics, PostureClassifier, extract_pose_metrics
from unslouch_daemon.vision import extract_pose_3d


def _lm(x: float, y: float, vis: float = 0.95) -> SimpleNamespace:
    return SimpleNamespace(x=x, y=y, z=0.0, visibility=vis)


def test_extract_pose_metrics_45_degree_upright_vs_slouch_and_phone() -> None:
    upright = [_lm(0.5, 0.9, 0.1)] * 33
    upright[0] = _lm(0.52, 0.30)   # nose
    upright[7] = _lm(0.49, 0.29)   # left ear
    upright[8] = _lm(0.54, 0.29, 0.55)
    upright[11] = _lm(0.46, 0.48)  # left shoulder
    upright[12] = _lm(0.60, 0.48)  # right shoulder
    upright[23] = _lm(0.47, 0.78)  # left hip
    upright[24] = _lm(0.59, 0.78)  # right hip

    m_up = extract_pose_metrics(upright)
    assert m_up.present
    assert m_up.ear_drop > 0.7
    assert m_up.wrist_raised is False

    # Slouched: head drops down and juts forward
    slouched = list(upright)
    slouched[0] = _lm(0.64, 0.42)
    slouched[7] = _lm(0.59, 0.41)
    slouched[8] = _lm(0.62, 0.41, 0.55)
    m_slouch = extract_pose_metrics(slouched)
    assert m_slouch.present
    assert m_slouch.ear_drop < m_up.ear_drop
    assert m_slouch.neck_angle_deg > m_up.neck_angle_deg

    # Phone check: wrist raised near chest/face
    phone = list(upright)
    phone[15] = _lm(0.54, 0.44, 0.9)
    m_phone = extract_pose_metrics(phone)
    assert m_phone.wrist_raised is True


def test_posture_classifier_phone_leeway_motion_gating_and_hysteresis() -> None:
    clf = PostureClassifier()
    good_sit = PoseMetrics(
        True, ear_drop=1.0, head_forward=0.18, shoulder_tilt=0.05,
        head_y=0.62, shoulder_y=0.76, neck_angle_deg=22.0, head_pitch=0.05, confidence=0.95
    )
    stand = PoseMetrics(
        True, ear_drop=0.92, head_forward=0.10, shoulder_tilt=0.04,
        head_y=0.45, shoulder_y=0.59, neck_angle_deg=14.0, head_pitch=0.04, confidence=0.95
    )
    phone_check = PoseMetrics(
        True, ear_drop=0.72, head_forward=0.38, shoulder_tilt=0.06,
        head_y=0.65, shoulder_y=0.76, neck_angle_deg=41.0, head_pitch=0.30,
        wrist_raised=True, confidence=0.95
    )
    heavy_slouch = PoseMetrics(
        True, ear_drop=0.55, head_forward=0.52, shoulder_tilt=0.18,
        head_y=0.69, shoulder_y=0.82, neck_angle_deg=48.0, head_pitch=0.10,
        wrist_raised=False, confidence=0.95
    )

    # Settle and calibrate sitting
    for i in range(6):
        clf.update(good_sit, now=1.0 + i * 0.2)
    sit_snap = clf.snapshot_for_calibration()
    assert sit_snap is not None
    clf.set_calibration({
        "sitting": sit_snap,
        "standing": {**sit_snap, "head_y": 0.45, "shoulder_y": 0.59, "neck_angle_deg": 14.0},
    })

    # Checking phone for 10 seconds with 10s base grace gets 3x leeway -> MUST NOT trigger slouch!
    t = 3.0
    for _ in range(50):  # 10s at 5 FPS
        s_phone = clf.update(phone_check, slouch_grace_seconds=10.0, now=t)
        t += 0.2
    assert s_phone["posture_state"] == "good"
    assert s_phone["context"] == "phone_or_glance"

    # Returning to upright drains debt cleanly
    for _ in range(25):
        clf.update(good_sit, slouch_grace_seconds=10.0, recovery_seconds=3.0, now=t)
        t += 0.2
    assert clf.slouch_debt == 0.0

    # Real sustained slouch past grace triggers slouching
    for _ in range(65):  # 13s at 5 FPS
        s_slouch = clf.update(heavy_slouch, slouch_grace_seconds=10.0, now=t)
        t += 0.2
    assert s_slouch["posture_state"] == "slouching"

    # Standing up cleanly switches activity after 3s settle window and clears slouching
    for _ in range(35):  # 7s at 5 FPS
        s_stand = clf.update(stand, recovery_seconds=2.5, now=t)
        t += 0.2
    assert s_stand["activity_state"] == "standing"
    assert s_stand["posture_state"] == "good"


def test_personality_delivery_lock_and_cooldown_prevents_spam() -> None:
    engine = PersonalityEngine(companion_name="Veebo", seed=42)

    # First slouch -> nudge (level 1)
    _, ev1, new1 = engine.update("slouching", "sitting", dt=0.2, nudge_cooldown_seconds=45.0, now=100.0)
    assert new1 is True
    assert ev1 is not None and ev1["mood"] == "nudge"

    # User straightens up 1 second mid-sentence -> MUST NOT interrupt Veebo mid-delivery!
    _, ev_mid, _ = engine.update("good", "sitting", dt=0.2, nudge_cooldown_seconds=45.0, is_speaking=True, now=101.0)
    assert ev_mid is None

    # After speech finishes AND user stays upright >= 2.5s -> calm happy recovery praise
    for i in range(15):
        _, ev_rec, _ = engine.update(
            "good", "sitting", dt=0.2, nudge_cooldown_seconds=45.0, is_speaking=False, now=108.0 + i * 0.2
        )
        if ev_rec is not None:
            break
    assert ev_rec is not None and ev_rec["mood"] == "happy"

    # Slouching again 15s later (inside 45s cooldown!) -> MUST NOT spam another nudge yet
    _, ev_early, _ = engine.update("slouching", "sitting", dt=0.2, nudge_cooldown_seconds=45.0, now=125.0)
    assert ev_early is None

    # After cooldown expires (t=150s) -> escalates cleanly to teasing (level 2)
    _, ev2, _ = engine.update("slouching", "sitting", dt=0.2, nudge_cooldown_seconds=45.0, now=150.0)
    assert ev2 is not None and ev2["mood"] == "teasing"
    assert engine.state.annoyance_level == 2

    # Shuffle bag doesn't repeat lines consecutively
    lines = [engine.emit_popup("nudge", now=300.0 + i * 10)["message"] for i in range(5)]
    assert len(set(lines)) == 5


def test_fastapi_endpoints_and_storage(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    app = create_app(db_path=db, enable_hardware=False)
    with TestClient(app) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

        upd = client.post(
            "/api/settings",
            json={"companion_name": "MiniWeebo", "slouch_grace_seconds": 14.0, "nudge_cooldown_seconds": 60.0},
        )
        assert upd.status_code == 200
        assert upd.json()["settings"]["slouch_grace_seconds"] == 14.0
        assert upd.json()["settings"]["nudge_cooldown_seconds"] == 60.0

        trig = client.post("/api/demo/trigger", json={"action": "mood", "mood": "annoyed"})
        assert trig.status_code == 200
        assert trig.json()["event"]["mood"] == "annoyed"

        sim = client.post("/api/demo/trigger", json={"action": "simulate", "posture": "good"})
        assert sim.status_code == 200
        cal = client.post("/api/calibrate/sitting")
        assert cal.status_code == 200
        assert cal.json()["calibration"]["sitting"] is not None

        # Meeting Mode toggle swaps SFX to discreet meeting_chime and records meeting_mode
        mm = client.post("/api/meeting-mode/toggle")
        assert mm.status_code == 200
        assert mm.json()["meeting_mode"] is True

        trig_mm = client.post("/api/demo/trigger", json={"action": "mood", "mood": "annoyed"})
        assert trig_mm.status_code == 200
        assert trig_mm.json()["event"]["sfx"] == "meeting_chime"


def test_activity_analyzer_detects_eating_phone_drinking_and_pauses_slouch() -> None:
    analyzer = ActivityAnalyzer()

    # 1. Cell phone detected -> relaxed leeway
    snap_phone = analyzer.update(
        present=True,
        gestures=PoseGestures(),
        objects=[DetectedObject(label="cell phone", score=0.82)],
        now=10.0,
    )
    assert snap_phone.activity == "phone"
    assert snap_phone.leeway_mode == "relaxed"

    # 2. Bowl / fork detected -> eating pauses posture nagging completely
    snap_eat = analyzer.update(
        present=True,
        gestures=PoseGestures(hand_near_mouth=True),
        objects=[DetectedObject(label="bowl", score=0.78)],
        now=20.0,
    )
    assert snap_eat.activity == "eating"
    assert snap_eat.leeway_mode == "pause"

    # Verify PostureClassifier pauses slouch accumulation during eating
    clf = PostureClassifier()
    slouch_pose = PoseMetrics(
        True, ear_drop=0.30, head_forward=0.55, shoulder_tilt=0.20,
        head_y=0.65, shoulder_y=0.78, neck_angle_deg=45.0, confidence=0.95
    )
    for i in range(40):
        st = clf.update(
            slouch_pose,
            slouch_grace_seconds=4.0,
            activity_context=snap_eat.activity,
            leeway_mode=snap_eat.leeway_mode,
            now=30.0 + i * 0.2,
        )
    assert st["posture_state"] == "good"
    assert st["slouch_debt"] == 0.0

    # 3. Repeated hand-to-mouth cycles without visible object still detect eating
    a2 = ActivityAnalyzer()
    a2.update(present=True, gestures=PoseGestures(hand_near_mouth=True), now=1.0)
    a2.update(present=True, gestures=PoseGestures(hand_near_mouth=False), now=3.0)
    snap_bite = a2.update(present=True, gestures=PoseGestures(hand_near_mouth=True), now=6.0)
    assert snap_bite.activity == "eating"
    assert snap_bite.leeway_mode == "pause"


def test_forward_neck_and_chair_seating_diagnostics_and_cues() -> None:
    clf = PostureClassifier()
    upright = PoseMetrics(
        True, ear_drop=0.95, head_forward=0.16, shoulder_tilt=0.04,
        head_y=0.58, shoulder_y=0.72, neck_angle_deg=18.0, torso_angle_deg=1.0,
        torso_length=0.28, hips_visible=True, confidence=0.95
    )
    for i in range(6):
        clf.update(upright, now=1.0 + i * 0.2)
    cal = clf.snapshot_for_calibration()
    assert cal is not None
    clf.set_calibration({"sitting": cal, "standing": None})

    # 1. Pure forward neck (ears jutting forward while torso remains upright)
    fwd_neck = PoseMetrics(
        True, ear_drop=0.92, head_forward=0.45, shoulder_tilt=0.04,
        head_y=0.59, shoulder_y=0.72, neck_angle_deg=38.0, torso_angle_deg=2.0,
        torso_length=0.28, hips_visible=True, confidence=0.95
    )
    t = 4.0
    for _ in range(35):
        st_neck = clf.update(fwd_neck, slouch_grace_seconds=5.0, strict_neck_guard=True, now=t)
        t += 0.2
    assert st_neck["neck_status"] == "forward_head"
    assert st_neck["primary_issue"] == "forward_neck"
    assert st_neck["posture_state"] == "slouching"

    # Verify PersonalityEngine gives a neck-specific cue!
    engine = PersonalityEngine(seed=7)
    _, ev_neck, _ = engine.update(
        "slouching", "sitting", dt=0.2, primary_issue="forward_neck", now=100.0
    )
    assert ev_neck is not None
    assert any(word in ev_neck["message"].lower() for word in ("neck", "chin", "head", "ears"))

    # 2. Chair C-slump (reclined torso + compressed torso_length + dropped shoulders)
    clf2 = PostureClassifier({"sitting": cal, "standing": None})
    chair_slump = PoseMetrics(
        True, ear_drop=0.68, head_forward=0.20, shoulder_tilt=0.06,
        head_y=0.66, shoulder_y=0.80, neck_angle_deg=22.0, torso_angle_deg=-18.0,
        torso_length=0.20, hips_visible=True, confidence=0.95
    )
    t2 = 1.0
    for _ in range(35):
        st_chair = clf2.update(chair_slump, slouch_grace_seconds=5.0, now=t2)
        t2 += 0.2
    assert st_chair["chair_posture"] == "chair_slump"
    assert st_chair["primary_issue"] == "chair_slump"
    assert st_chair["posture_state"] == "slouching"


def test_physical_chair_box_fuses_with_sit_stand_detection() -> None:
    clf = PostureClassifier()
    chair_box = (0.30, 0.55, 0.72, 0.96)

    # Person seated inside the chair box -> sitting
    seated = PoseMetrics(
        True, ear_drop=0.85, head_forward=0.14, shoulder_tilt=0.04,
        head_y=0.45, shoulder_x=0.50, shoulder_y=0.58, hip_y=0.82,
        neck_angle_deg=16.0, hips_visible=True, confidence=0.95
    )
    t = 1.0
    for _ in range(10):
        st = clf.update(seated, chair_box=chair_box, now=t)
        t += 0.2
    assert st["chair_detected"] is True
    assert st["seated_in_chair"] is True
    assert st["activity_state"] == "sitting"

    # Person stands well above the chair box -> transitions cleanly to standing after 3s settle
    standing_clear = PoseMetrics(
        True, ear_drop=0.88, head_forward=0.12, shoulder_tilt=0.03,
        head_y=0.18, shoulder_x=0.50, shoulder_y=0.30, hip_y=0.50,
        neck_angle_deg=14.0, hips_visible=True, confidence=0.95
    )
    for _ in range(30):  # 6 seconds
        st2 = clf.update(standing_clear, chair_box=chair_box, now=t)
        t += 0.2
    assert st2["chair_detected"] is True
    assert st2["seated_in_chair"] is False
    assert st2["activity_state"] == "standing"


def test_chin_up_neck_overcorrection_detection_and_cue() -> None:
    clf = PostureClassifier()
    neutral = PoseMetrics(
        True, ear_drop=0.92, head_forward=0.15, shoulder_tilt=0.04,
        head_y=0.55, shoulder_y=0.70, neck_angle_deg=17.0, chin_tilt_deg=1.0,
        head_pitch=0.03, torso_angle_deg=0.0, torso_length=0.28, hips_visible=True, confidence=0.95
    )
    for i in range(6):
        clf.update(neutral, now=1.0 + i * 0.2)
    cal = clf.snapshot_for_calibration()
    assert cal is not None
    clf.set_calibration({"sitting": cal, "standing": None})

    # User overcorrects by tilting chin upward (+20° chin_tilt_deg, negative head_pitch)
    chin_up = PoseMetrics(
        True, ear_drop=0.94, head_forward=0.14, shoulder_tilt=0.04,
        head_y=0.54, shoulder_y=0.70, neck_angle_deg=16.0, chin_tilt_deg=21.0,
        head_pitch=-0.18, torso_angle_deg=0.0, torso_length=0.28, hips_visible=True, confidence=0.95
    )
    t = 4.0
    for _ in range(35):
        st = clf.update(chin_up, slouch_grace_seconds=5.0, strict_neck_guard=True, now=t)
        t += 0.2
    assert st["neck_status"] == "chin_up"
    assert st["primary_issue"] == "neck_overextended"
    assert st["posture_state"] == "slouching"

    engine = PersonalityEngine(seed=11)
    _, ev, _ = engine.update(
        "slouching", "sitting", dt=0.2, primary_issue="neck_overextended", now=100.0
    )
    assert ev is not None
    assert "chin" in ev["message"].lower()


def test_stretch_coach_vision_holds_and_shrug_rep_counting() -> None:
    # 1. Verify extract_coach_signals recognizes Overhead Sky Reach
    lm_reach = [_lm(0.5, 0.5)] * 33
    lm_reach[0] = _lm(0.50, 0.36)   # nose
    lm_reach[7] = _lm(0.46, 0.35)   # left ear
    lm_reach[8] = _lm(0.54, 0.35)   # right ear
    lm_reach[11] = _lm(0.42, 0.54)  # left shoulder
    lm_reach[12] = _lm(0.58, 0.54)  # right shoulder
    lm_reach[13] = _lm(0.40, 0.32)  # elbows up
    lm_reach[14] = _lm(0.60, 0.32)
    lm_reach[15] = _lm(0.42, 0.16)  # wrists high above head!
    lm_reach[16] = _lm(0.58, 0.16)
    sig_reach = extract_coach_signals(lm_reach)
    assert sig_reach["overhead_reach"] is True

    # 2. Guided overhead reach completes after 8s hold
    coach = StretchCoach()
    st, cue = coach.start(exercise_id="overhead_reach")
    assert st["active"] is True
    assert "Overhead Sky Reach" in cue["speech"]

    completed = False
    for i in range(42):  # 8.4s at 5 FPS
        st, _, done = coach.update(sig_reach, {"neck_status": "aligned"}, dt=0.2, now=10.0 + i * 0.2)
        if done:
            completed = True
            break
    assert completed is True
    assert st["active"] is False
    assert "overhead_reach" in st["completed_in_session"]

    # 3. Shoulder shrug rep counting (5 cycles of shrug up -> relax down)
    coach2 = StretchCoach()
    coach2.start(exercise_id="shoulder_shrugs")
    relaxed = {"present": True, "shoulder_y": 0.56, "ear_sh_gap": 0.90}
    shrugged = {"present": True, "shoulder_y": 0.51, "ear_sh_gap": 0.62}
    t = 1.0
    # Prime baseline
    for _ in range(3):
        coach2.update(relaxed, {}, dt=0.2, now=t)
        t += 0.2
    done_shrugs = False
    for _ in range(5):
        coach2.update(shrugged, {}, dt=0.2, now=t)
        t += 0.2
        st_s, _, done = coach2.update(relaxed, {}, dt=0.2, now=t)
        t += 0.2
        if done:
            done_shrugs = True
    assert done_shrugs is True
    assert "shoulder_shrugs" in st_s["completed_in_session"]


def test_front_facing_3d_depth_and_head_scale_forward_neck_and_recline() -> None:
    clf = PostureClassifier()
    # Straight-on upright baseline (frontality ~ 0.9, nose centered between ears)
    front_upright = PoseMetrics(
        True, ear_drop=0.80, head_forward=0.03, head_scale_ratio=0.38,
        neck_depth_z=0.10, torso_depth_z=0.02, shoulder_span=0.34, frontality=0.88,
        shoulder_tilt=0.03, head_y=0.36, shoulder_x=0.50, shoulder_y=0.55, hip_y=0.84,
        neck_angle_deg=12.0, chin_tilt_deg=0.0, torso_angle_deg=1.0, torso_length=0.29,
        hips_visible=True, head_pitch=0.02, confidence=0.96,
    )
    for i in range(6):
        clf.update(front_upright, now=1.0 + i * 0.2)
    cal = clf.snapshot_for_calibration()
    assert cal is not None
    clf.set_calibration({"sitting": cal, "standing": None})

    # 1. Straight-on forward head jut: 2D head_forward stays ~0.03, BUT head_scale_ratio grows +18% & neck_depth_z jumps!
    front_fwd_neck = PoseMetrics(
        True, ear_drop=0.76, head_forward=0.04, head_scale_ratio=0.45,
        neck_depth_z=0.40, torso_depth_z=0.03, shoulder_span=0.34, frontality=0.88,
        shoulder_tilt=0.03, head_y=0.37, shoulder_x=0.50, shoulder_y=0.55, hip_y=0.84,
        neck_angle_deg=24.0, chin_tilt_deg=0.0, torso_angle_deg=1.0, torso_length=0.29,
        hips_visible=True, head_pitch=0.04, confidence=0.96,
    )
    t = 4.0
    for _ in range(35):
        st = clf.update(front_fwd_neck, slouch_grace_seconds=5.0, strict_neck_guard=True, now=t)
        t += 0.2
    assert st["camera_view"] == "front"
    assert st["neck_status"] == "forward_head"
    assert st["primary_issue"] == "forward_neck"
    assert st["posture_state"] == "slouching"

    # 2. Straight-on chair recline / C-slump: shoulders narrow & recede in Z while dropping in Y
    clf2 = PostureClassifier({"sitting": cal, "standing": None})
    front_recline = PoseMetrics(
        True, ear_drop=0.68, head_forward=0.03, head_scale_ratio=0.37,
        neck_depth_z=0.10, torso_depth_z=-0.28, shoulder_span=0.28, frontality=0.86,
        shoulder_tilt=0.04, head_y=0.43, shoulder_x=0.50, shoulder_y=0.61, hip_y=0.84,
        neck_angle_deg=14.0, chin_tilt_deg=0.0, torso_angle_deg=-15.0, torso_length=0.23,
        hips_visible=True, head_pitch=0.02, confidence=0.96,
    )
    t2 = 1.0
    for _ in range(35):
        st2 = clf2.update(front_recline, slouch_grace_seconds=5.0, now=t2)
        t2 += 0.2
    assert st2["camera_view"] == "front"
    assert st2["chair_posture"] == "chair_slump"
    assert st2["posture_state"] == "slouching"


def test_extract_pose_3d_world_joints() -> None:
    lms = [SimpleNamespace(x=0.0, y=0.0, z=0.0, visibility=0.95) for _ in range(33)]
    lms[0] = SimpleNamespace(x=0.0, y=-0.62, z=-0.18, visibility=0.98)
    lms[11] = SimpleNamespace(x=-0.18, y=-0.45, z=0.0, visibility=0.97)
    lms[12] = SimpleNamespace(x=0.18, y=-0.45, z=0.0, visibility=0.97)
    lms[23] = SimpleNamespace(x=-0.12, y=0.0, z=0.0, visibility=0.95)
    lms[24] = SimpleNamespace(x=0.12, y=0.0, z=0.0, visibility=0.95)
    joints = extract_pose_3d(lms, None)
    assert len(joints) == 13
    nose = next(j for j in joints if j["id"] == 0)
    assert nose["y"] > 1.0  # Head sits above shoulder/hip origin (+Y up)
    assert nose["z"] > 0.0  # Nose points forward toward viewer (+Z forward)


def test_small_jitter_never_locks_moving_or_falsely_flags_forward_neck() -> None:
    clf = PostureClassifier()
    base = PoseMetrics(
        True, ear_drop=1.0, head_forward=0.22, shoulder_tilt=0.08,
        head_y=0.45, shoulder_y=0.70, neck_angle_deg=30.0, chin_tilt_deg=-10.0,
        frontality=0.30, confidence=0.95,
    )
    for i in range(6):
        clf.update(base, now=1.0 + i * 0.2)
    cal = clf.snapshot_for_calibration()
    assert cal is not None
    clf.set_calibration({"sitting": cal, "standing": cal})

    # Simulate realistic 5 FPS MediaPipe jitter (+3.5° neck, ±0.015 y jitter, +0.16 head_forward jitter)
    t = 3.0
    for i in range(40):
        jitter = PoseMetrics(
            True,
            ear_drop=0.98 + (0.01 if i % 2 == 0 else -0.01),
            head_forward=0.36 + (0.02 if i % 2 == 0 else -0.02),
            shoulder_tilt=0.09,
            head_y=0.45 + (0.012 if i % 2 == 0 else -0.012),
            shoulder_y=0.70 + (0.010 if i % 2 == 0 else -0.010),
            neck_angle_deg=33.5,
            chin_tilt_deg=-12.0,
            frontality=0.30,
            confidence=0.95,
        )
        st = clf.update(jitter, slouch_grace_seconds=5.0, strict_neck_guard=True, now=t)
        t += 0.2

    # Must NEVER get stuck in moving or false-trigger slouching on 3.5° drift!
    assert st["context"] == "settled"
    assert st["posture_state"] == "good"
    assert st["slouch_debt"] == 0.0


def test_onboarding_endpoints_and_persistence(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "onboarding.db", enable_hardware=False)
    with TestClient(app) as client:
        st0 = client.get("/api/state").json()
        assert st0["settings"]["onboarding_completed"] is False

        r_act = client.post("/api/onboarding/active", json={"active": True})
        assert r_act.status_code == 200
        assert r_act.json()["onboarding_active"] is True

        r_spk = client.post(
            "/api/onboarding/speak",
            json={"text": "Sit tall and click Calibrate Sitting!", "mood": "happy"},
        )
        assert r_spk.status_code == 200
        assert r_spk.json()["spoken"] is True

        # Enable demo pose and calibrate silently for onboarding
        client.post("/api/demo/trigger", json={"action": "simulate", "posture": "good"})
        r_cal = client.post("/api/calibrate/sitting?silent=1")
        assert r_cal.status_code == 200
        assert r_cal.json()["calibration"]["sitting"] is not None

        r_done = client.post("/api/settings", json={"onboarding_completed": True})
        assert r_done.status_code == 200
        assert r_done.json()["settings"]["onboarding_completed"] is True

        r_off = client.post("/api/onboarding/active", json={"active": False})
        assert r_off.status_code == 200
        assert r_off.json()["onboarding_active"] is False









