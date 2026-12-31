import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { Boundary } from "./Boundary";
import { watchForErrors } from "./report";
import "@fontsource-variable/fraunces/index.css";
import "@fontsource-variable/fraunces/opsz-italic.css";
import "@fontsource-variable/manrope/index.css";
import "./styles.css";

watchForErrors();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Boundary>
      <App />
    </Boundary>
  </StrictMode>,
);
