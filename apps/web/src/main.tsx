import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./fonts.css";
import "./styles.css";
import "./premium.css";
import { App } from "./App";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { applyPreferences, loadPreferences } from "./lib/preferences";

applyPreferences(loadPreferences());

const root = document.getElementById("root");
if (root === null) throw new Error("Root element not found");
createRoot(root).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
