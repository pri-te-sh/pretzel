import React from "react";
import { Dashboard } from "./components/Dashboard";
import { FloatingOverlay } from "./components/FloatingOverlay";

export const App: React.FC = () => {
  const isOverlay = window.location.pathname.startsWith("/overlay");
  return isOverlay ? <FloatingOverlay /> : <Dashboard />;
};

export default App;
