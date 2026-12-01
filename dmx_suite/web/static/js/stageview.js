// The stage view (v12.1): the one light display used by the Autopilot and Live pages, so the two can't drift
// apart - same LightGrid renderer, same v10 display chain (sim.js settings), same box, sizing and haze badge.
// Pages add their extras through options, on top of the shared drawing:
//   centre: show the stage centrelines (Live toggle)      marks: called each frame for held lights (Live)
// (v15: the stage in metres and Follow drag left Live for the 3D window; Layout attaches its own stage layer)
import { LightGrid } from "./grid.js";

export class StageView {
  constructor(host, opts = {}) {
    host.classList.add("grid-host", "strip", "stageview");
    host.classList.remove("live");
    this.host = host;
    this.opts = opts;
    this.grid = new LightGrid(host, opts.centre !== undefined ? { centre: opts.centre } : {});
  }

  build(cat) {
    this.grid.build(cat);
  }

  update(s) {
    this.grid.update(s.fixtures, s.haze);
    if (this.opts.marks) this.grid.mark(this.opts.marks(s));
  }
}
