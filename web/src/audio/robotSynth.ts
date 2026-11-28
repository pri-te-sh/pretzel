/**
 * Procedural Web Audio synthesizer for playful Weebo-style robot chirps, trills,
 * curious scans, happy chimes, and grumpy buzzes—zero external audio files needed.
 */

class RobotSoundEngine {
  private ctx: AudioContext | null = null;

  private ensureContext(): AudioContext | null {
    if (typeof window === "undefined") return null;
    if (!this.ctx) {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return null;
      this.ctx = new AudioCtx();
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  public unlock(): void {
    this.ensureContext();
  }

  private playTone(
    freqStart: number,
    freqEnd: number,
    startOffset: number,
    duration: number,
    type: OscillatorType = "sine",
    gainPeak = 0.14
  ): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime + startOffset;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freqStart, now);
    osc.frequency.exponentialRampToValueAtTime(Math.max(40, freqEnd), now + duration);

    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(gainPeak, now + Math.min(0.02, duration * 0.25));
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + duration + 0.02);
  }

  public play(sfx: string): void {
    if (!sfx || sfx === "none") return;

    switch (sfx) {
      case "happy_chirp":
        // Bright ascending Weebo warble
        this.playTone(580, 920, 0, 0.11, "sine", 0.12);
        this.playTone(760, 1240, 0.09, 0.14, "triangle", 0.11);
        this.playTone(1046, 1568, 0.2, 0.16, "sine", 0.12);
        break;

      case "recovery_chime":
        // Warm gratifying major triad chime
        this.playTone(523.25, 523.25, 0, 0.14, "sine", 0.11);
        this.playTone(659.25, 659.25, 0.08, 0.16, "sine", 0.11);
        this.playTone(783.99, 1046.5, 0.16, 0.22, "triangle", 0.13);
        break;

      case "curious_scan":
        // Playful sci-fi sonar trill
        this.playTone(640, 1120, 0, 0.13, "sine", 0.1);
        this.playTone(880, 740, 0.13, 0.09, "sine", 0.08);
        this.playTone(960, 1340, 0.22, 0.12, "triangle", 0.1);
        break;

      case "gentle_boop":
        // Friendly double boop
        this.playTone(460, 540, 0, 0.1, "sine", 0.12);
        this.playTone(540, 420, 0.12, 0.14, "sine", 0.11);
        break;

      case "tease_wobble":
        // Cheeky cartoon slide-boop
        this.playTone(720, 420, 0, 0.14, "triangle", 0.12);
        this.playTone(430, 680, 0.14, 0.13, "triangle", 0.11);
        this.playTone(620, 390, 0.27, 0.15, "sine", 0.11);
        break;

      case "annoyed_buzz":
        // Grumpy robot grumble-beep
        this.playTone(260, 175, 0, 0.16, "sawtooth", 0.08);
        this.playTone(230, 145, 0.19, 0.2, "sawtooth", 0.08);
        break;

      case "dramatic_alarm":
        // Theatrical playful sci-fi triple trill
        this.playTone(680, 440, 0, 0.13, "square", 0.06);
        this.playTone(720, 460, 0.16, 0.13, "square", 0.06);
        this.playTone(840, 340, 0.32, 0.26, "sawtooth", 0.08);
        break;

      case "stand_fanfare":
        // Cheerful 4-note level-up arpeggio
        this.playTone(523.25, 523.25, 0, 0.1, "triangle", 0.11);
        this.playTone(659.25, 659.25, 0.09, 0.1, "triangle", 0.11);
        this.playTone(783.99, 783.99, 0.18, 0.1, "triangle", 0.11);
        this.playTone(1046.5, 1174.6, 0.27, 0.22, "sine", 0.13);
        break;

      case "meeting_chime":
        // Discreet, soft warm two-note marimba chime for meetings (non-intrusive!)
        this.playTone(587.33, 587.33, 0, 0.16, "sine", 0.075);
        this.playTone(880.0, 880.0, 0.11, 0.24, "sine", 0.065);
        break;

      default:
        this.playTone(540, 720, 0, 0.12, "sine", 0.1);
    }
  }
}

export const robotSynth = new RobotSoundEngine();
