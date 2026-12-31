import { Component, type ReactNode } from "react";
import { report, whatBroke } from "./report";

/** One page that breaks says so and offers a way on. Without this, any fault left the whole screen empty. */
export class Boundary extends Component<{ children: ReactNode; quiet?: boolean }, { broke: string }> {
  state = { broke: "" };

  static getDerivedStateFromError(e: unknown) {
    return { broke: whatBroke(e) };
  }

  componentDidCatch(e: unknown) {
    report("screen", e);
  }

  render() {
    if (!this.state.broke) return this.props.children;
    if (this.props.quiet) return null; // only decoration
    const late = this.state.broke === "download";
    return (
      <div className="glass card broke" role="alert">
        <h2>{late ? "This page couldn't load" : "This page stopped working"}</h2>
        <p>
          {late
            ? "Your connection dropped, or Soulplex was just updated. Reload to carry on."
            : "It's a fault on our side. What you saved is safe. The team is told which page broke, not who you are or what you wrote."}
        </p>
        <div className="btn-row">
          <button className="btn primary" onClick={() => location.reload()}>Reload</button>
          {!/^#?\/?(home)?$/.test(location.hash) && (
            <button className="btn ghost" onClick={() => { location.hash = "/home"; location.reload(); }}>Back to the start</button>
          )}
        </div>
      </div>
    );
  }
}
