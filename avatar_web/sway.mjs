// Procedural sway while talking (VTuber-style): the torso leans side to side on a slow,
// slightly irregular rhythm, the head counter-tilts and nods with the voice. It is layered on
// top of whatever the mixer posed this frame and fades out while a VRMA gesture or idle plays,
// so lines with an action keep their motion and lines without one ("neutral") sway.
export const SWAY_DEFAULTS = Object.freeze({enabled: true, strength: 1, speed: 1, idle: .3});
const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
// Radians at strength 1: [pitch, yaw, roll] factors of the lean wave (s), turn wave (n) and voice nod (v).
const BONES = {
  spine: {roll: .045, yaw: .018},
  chest: {roll: .02, yaw: .008},
  neck: {roll: -.018},
  head: {roll: -.03, yaw: .02, nod: .045},
};

export class Sway {
  constructor(settings = {}) {
    this.weight = 0; this.phase = 0; this.voice = 0;
    this.configure(settings);
  }
  configure(settings = {}) {
    const merged = {...SWAY_DEFAULTS, ...this.settings, ...settings};
    this.settings = {
      enabled: merged.enabled !== false,
      strength: clamp(Number(merged.strength) || 0, 0, 2),
      speed: clamp(Number(merged.speed) || SWAY_DEFAULTS.speed, .5, 2),
      idle: clamp(Number(merged.idle) || 0, 0, 1),
    };
    return this.settings;
  }
  // talking: audio is playing; blocked: a VRMA gesture/idle owns the body; voice: mouth 0..1.
  update(dt, {talking = false, blocked = false, voice = 0, reduced = false} = {}) {
    const {enabled, strength, speed, idle} = this.settings;
    const goal = !enabled || reduced || blocked ? 0 : (talking ? 1 : idle) * strength;
    this.weight += (goal - this.weight) * (1 - Math.exp(-4 * dt));  // ~0.25 s to blend in/out
    if (Math.abs(this.weight - goal) < 1e-4) this.weight = goal;
    this.phase += dt * speed;
    this.voice += (clamp(voice, 0, 1) - this.voice) * (1 - Math.exp(-10 * dt));
    return this.weight;
  }
  // {bone: {pitch, yaw, roll}} for the normalized humanoid bones; empty when at rest.
  pose() {
    if (this.weight < 1e-4) return {};
    const t = this.phase, w = this.weight;
    const lean = (Math.sin(t * 2.6) + .35 * Math.sin(t * 1.1 + 1.7)) / 1.35;  // ~0.4 Hz, never quite periodic
    const turn = Math.sin(t * 1.7 + .6);
    const nod = this.voice * (.6 + .4 * Math.sin(t * 6.5));  // nods follow the loudness of speech
    const out = {};
    for (const [bone, k] of Object.entries(BONES)) {
      out[bone] = {pitch: w * (k.nod || 0) * nod, yaw: w * (k.yaw || 0) * turn, roll: w * (k.roll || 0) * lean};
    }
    return out;
  }
}
