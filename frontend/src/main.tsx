import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "@/app/App";
import "./styles/looseleaf.css";
import "./styles/echoloop.css";
import "./styles/study-pages.css";

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
