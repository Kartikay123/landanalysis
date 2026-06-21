import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";

// StrictMode intentionally omitted: its dev-only double-mount re-initialises the
// imperative MapLibre instance, which is unnecessary churn for a map app.
ReactDOM.createRoot(document.getElementById("root")!).render(<App />);
