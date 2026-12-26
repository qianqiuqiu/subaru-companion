import "../styles/design-tokens.css";
import "../styles/reset.css";
import "./settings.css";
import { createRoot } from "react-dom/client";
import { SettingsApp } from "./SettingsApp";

createRoot(document.getElementById("root")!).render(<SettingsApp />);
