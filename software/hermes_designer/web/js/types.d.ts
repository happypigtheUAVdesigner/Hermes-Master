/* Hermes Designer domain types.
 * Used only by the TypeScript checker (JSDoc `import('./types')`); never loaded by the browser.
 * Conventions: every number is SI (m, m², kg, N, s, W, J, Pa) and every angle is in RADIANS. */

export type ProvenanceStatus =
  | 'specified' | 'assumed' | 'estimated' | 'calculated' | 'manufacturer'
  | 'measured' | 'cad' | 'ground' | 'flight';

/** Absolute low/high bounds in SI, for the low/nominal/high uncertainty cases. */
export interface Uncertainty { low: number | null; high: number | null; }

export interface InputRecord {
  value: number;
  status: ProvenanceStatus;
  source: string;
  ref: string;
  date: string;
  notes: string;
  uncertainty: Uncertainty | null;
  validity: { min?: number; max?: number } | null;
  /** Loading-case id this value applies to; null = all configurations. */
  config: string | null;
}

export type Values = Record<string, number>;
export type RatingLevel = 'g' | 'a' | 'r';
export type Rating = [RatingLevel, string];

/** Model-fidelity flag: marks equations whose validity for this aircraft is not established. */
export type Fidelity = 'low' | 'empirical' | 'legacy';

export interface VarDef {
  id: string; sym: string; name: string; dim: string; unit: string; group: string; desc: string;
  /** 'input' = design input; 'requirement' = mission requirement (specified). */
  kind?: 'input' | 'requirement';
  sug?: [number, string];
  hs?: string;
  rate?: (v: Values) => Rating | null;
  /** Value is set by the engine (e.g. analysis mass) and cannot be typed in the list. */
  readonly?: boolean;
  /** Override of the confidence-based significant figures (e.g. station coordinates). */
  sig?: number;
}

export interface Failure {
  status: 'error';
  code: string;
  message: string;
  suggestion?: string;
  requirement?: string;
}

export interface RuleDef {
  id: string; out: string; inp: string[];
  f: (v: Values) => number;
  eq: string;
  exact?: boolean;
  fallback?: boolean;
  note?: string;
  fail?: Failure;
  /** Checks the inputs before evaluation; returns a failure when they are outside the model's domain. */
  guard?: (v: Values) => Failure | null;
  fidelity?: Fidelity;
  limitation?: string;
}

export interface SolveSource { type: 'input' | 'rule' | 'layout' | 'engine'; rule?: string; note?: string; supersedes?: boolean; }

export interface Conflict { rule: string; out: string; have: number; calc: number; diff: number; }

export interface SolveResult {
  val: Values;
  src: Record<string, SolveSource>;
  fail: Record<string, Failure>;
  conflicts: Conflict[];
  comparisons: Conflict[];
}

export interface ExtraValue {
  value: number; type?: SolveSource['type']; note?: string;
  /** Value comes from a higher-fidelity source (e.g. multi-panel planform); rules producing it are compared, not conflicted. */
  supersedes?: boolean;
}

export interface ModelApi {
  GROUPS: [string, string][];
  VARS: VarDef[];
  byId: Record<string, VarDef>;
  rules: RuleDef[];
  ruleById: Record<string, RuleDef>;
  LAYOUT_IDS: string[];
  ENGINE_IDS: string[];
  MISSION_IDS: string[];
  STRUCT_IDS: string[];
  DRAG: string[];
  THR: string[];
  drag(v: Values): DragState;
  thr(v: Values): ThrustState;
  CTX: { thrustData: ThrustData | null };
}

export interface ConfidenceSummary { rank: number | null; weakest: string[]; lowFidelity: string[]; }

/* ───── aerodynamics / propulsion states passed to the core functions ───── */
export interface DragState { rho: number; W: number; S: number; a: number; tc: number; sweepC2: number; K: number; CD0: number; }
/** Imported full-throttle thrust vs airspeed: [V m/s, T N, P_elec W?, I A?] rows, ascending V. */
export interface ThrustData {
  name: string; source: string; date: string; notes: string;
  /** true if the data already includes installation effects (then k_inst is not applied) */
  installed: boolean;
  points: [number, number, (number | null)?, (number | null)?][];
}
/** Everything the coupled propulsion solver needs (SI). */
export interface ThrustState {
  rho: number; FSA: number; A: number;
  /** motor shaft-power limit */ Pmax: number;
  /** rotor diameter */ D: number; Kv: number; etaKv: number;
  /** open-circuit pack voltage at the battery state considered */ Voc: number;
  /** pack + wiring resistance */ R: number;
  /** current limit and which component sets it */ Ilim: number; IlimBy: string;
  /** minimum loaded pack voltage */ Vmin: number;
  /** η_m·η_ESC */ etaDrive: number;
  /** installed-thrust factor */ kInst: number;
  /** auxiliary electrical load */ Paux: number;
  data: ThrustData | null;
}
export type LimitCode = 'power' | 'rpm' | 'current' | 'battpower' | 'voltage';
export interface PropPoint {
  ua: number; lam: number; KF: number; KP: number;
  /** installed thrust */ T: number; Tchart: number;
  /** shaft power */ P: number; Pelec: number; I: number; Vload: number; rpm: number; rpmLim: number;
  /** installed propulsive efficiency T·V/P_shaft */ eta: number;
  extrapolated: boolean;
  violates: LimitCode | null;
  limitedBy: LimitCode | 'data' | null;
  source: 'model' | 'data';
  feasible: boolean;
  dataExceedsModel?: boolean;
}
export interface DragPoint { q: number; CL: number; CD: number; CDi: number; CDw: number; M: number; D: number; D0: number; Di: number; Dw: number; }
export interface FanPoint {
  ua: number; lam: number; KF: number; KP: number; eta: number; T: number; P: number;
  limitedBy: 'rpm' | 'power'; extrapolated: boolean;
}

/* ───── design state ───── */
export type Category = 'Propulsion' | 'ESC' | 'Battery' | 'Avionics' | 'Controls' | 'Wiring' | 'Structure' | 'Payload' | 'Other';

export interface Component {
  id: string; name: string; cat: Category | string;
  /** kg; null = not yet known (blocks CG). */
  mass: number | null;
  x: number | null; y: number | null; z: number | null;
  L: number | null; W: number | null; H: number | null;
  auto: 'wing' | null;
  releasable: boolean;
  cases: Record<string, boolean>;
  status: ProvenanceStatus;
  source: string;
  /** number of identical units at this station (mass is per unit) */ qty?: number;
  shape?: 'box' | 'cylinder' | 'reserved';
  /** axis along which L runs */ orient?: 'x' | 'y' | 'z';
  zones?: Zone[];
  adjustable?: boolean;
  travel?: { min: number | null; max: number | null };
  /** components sharing a move group travel together */ moveGroup?: string;
  /** reserved volumes allowed to pass through the skin (ducts at inlets/nozzle) */ allowOutside?: boolean;
}
export interface Zone { type: 'mount' | 'connector' | 'wiring' | 'cooling' | 'access' | 'removal'; dir: 'all' | '+x' | '-x' | '+y' | '-y' | '+z' | '-z'; size: number; }
export interface BodyStation { x: number; w: number; h: number; zc: number; }
export interface BodyEnvelope { stations: BodyStation[]; exponent: number; wall: number; skinClear: number; status: ProvenanceStatus; source: string; }

export interface LoadingCase {
  id: string; name: string;
  battMin: number | null; battMax: number | null; bayFwd: number | null; bayAft: number | null;
}

export interface ProjectMeta {
  name: string; version: string; description: string;
  created: string; modified: string; notes: string; tags: string[];
}

export type MassBasis = 'mtow' | 'configuration' | 'configurationGrowth';

export interface AnalysisSettings {
  /** Which mass the performance, loads and stall calculations use. */
  massBasis: MassBasis;
  /** Opt-in legacy non-lifting-fuselage neutral-point correction (not valid for a blended centre-body by default). */
  npBodyCorrection: boolean;
  /** Take-off method: vertical tail-sitter (fan thrust only) or catapult. */
  launchMode: 'vtol' | 'catapult';
}

export type SegmentKind = 'launch' | 'accel' | 'climb' | 'cruise' | 'dash' | 'turn' | 'loiter' | 'descent' | 'recovery' | 'reserve';
export type SpeedMode = 'value' | 'target' | 'turn' | 'climb' | 'launch' | 'stall' | 'bestEndurance' | 'bestRange';

/** One mission segment (SI). Unused fields are null. */
export interface Segment {
  id: string; name: string; kind: SegmentKind; speedMode: SpeedMode;
  /** speed for speedMode 'value' (m/s) */ V: number | null;
  /** multiplier for speedMode 'stall' */ k: number | null;
  /** altitude (m); null = design altitude */ h: number | null;
  duration: number | null; distance: number | null;
  /** height change magnitude for climb/descent (m) */ dh: number | null;
  /** climb or descent rate magnitude (m/s) */ roc: number | null;
  /** turn load factor */ n: number | null;
}

export interface MissionDef {
  segments: Segment[];
  /** Performance sweep settings (SI); null = automatic. */
  sweep: { Vmin: number | null; Vmax: number | null; n: number; h: number | null };
}

export interface DesignStateV3 {
  schema: 3;
  modelVersion: string;
  project: ProjectMeta;
  inputs: Record<string, InputRecord>;
  units: Record<string, string>;
  components: Component[];
  cases: LoadingCase[];
  activeCase: string;
  layout: { clearance: number };
  analysis: AnalysisSettings;
  mission: MissionDef;
  propulsion: { thrustData: ThrustData | null; useData: boolean };
  packaging: { body: BodyEnvelope | null };
  planform: PlanformDef;
  airfoils: Airfoil[];
  structure: StructureDef;
  requirements: RequirementsDef;
  trades: { defs: TradeDef[] };
  uncertainty: { items: UncertaintyItem[] | null };
  variants: Variant[];
  stability: { npSource: 'lowOrder' | 'user' | 'avl' | 'xflr5' | 'other' | 'test' };
  meta: { migratedFrom: number | null; migratedAt: string | null; anglesInRadians: true };
}

/** Saved state written by v1.0 of the app (commit f18ec05). Angles in DEGREES. */
export interface DesignStateV2 {
  version: 2;
  inputs: Record<string, number>;
  units: Record<string, string>;
  components: Array<Omit<Component, 'status' | 'source'>>;
  cases: LoadingCase[];
  activeCase: string;
  layout: { clearance: number };
}

/* ───── weight & balance ───── */
export interface PlacedItem { c: Component; mass: number; p: { x: number; y: number; z: number } }
export interface Envelope {
  x0: number; x1: number; z0: number; z1: number; l: number; w: number; h: number;
  top: [number, number][]; side: [number, number][];
}
export interface MassProps {
  m: number; mBatt: number; mProp: number;
  missing: Component[]; missingMass: Component[]; count: number; items: PlacedItem[];
  complete: boolean;
  x?: number; y?: number; z?: number; moment?: number; momentY?: number; momentZ?: number;
  Ixx?: number; Iyy?: number; Izz?: number; Ixz?: number;
  zThrust?: number;
  env: Envelope | null;
  /** Weakest provenance rank among the included components. */
  rank: number;
  /** mass by subsystem */ bySub: Record<string, number>;
}
export interface ConfigPoint { name: string; m: number; x: number; y: number; z: number; moment: number; batt: string; pay: string; }
export interface Configurations { points: ConfigPoint[]; need: string[]; }

export interface EngineRun {
  res: SolveResult;
  mp: MassProps;
  cfg: Configurations;
  extra: Record<string, ExtraValue>;
  conf: Record<string, ConfidenceSummary>;
  invalid: Record<string, Failure>;
  level: any;
  mission: any;
  packaging: any;
  trim: any;
  structure: any;
  planform: { active: boolean; errors: string[]; extra: Record<string, ExtraValue>; geo: any; overridden: string[] };
}

/* ───── planform & airfoils ───── */
/** One spanwise station of the half-wing (SI, radians). */
export interface PlanStation {
  y: number; xLE: number; c: number; z: number;
  /** geometric twist, nose-up positive (rad) */ twist: number;
  airfoil: string;
  /** the panel outboard of this station belongs to the centre-body */ body: boolean;
}
export interface PlanformDef { enabled: boolean; stations: PlanStation[]; status: ProvenanceStatus; source: string; }
export interface Polar {
  id: string; Re: number; Mach: number; transition: string; roughness: string; source: string;
  kind: 'solver' | 'test' | 'published'; date: string;
  /** original imported text, unchanged */ raw: string;
  /** [alpha (rad), Cl, Cd | null, Cm | null] */ points: [number, number, number | null, number | null][];
}
export interface Airfoil { id: string; name: string; tc: number | null; xc_m: number | null; source: string; polars: Polar[]; }

/* ───── structures ───── */
export interface Material {
  id: string; name: string;
  /** Pa */ E: number; G: number; sig_t: number; sig_c: number; tau: number;
  /** kg/m³ */ rho: number; source: string; status: ProvenanceStatus;
}
export interface MountAllow { allowZ: number | null; allowX: number | null; source: string }
export interface StructureDef {
  distribution: 'schrenk' | 'elliptic';
  spar: { type: 'tube' | 'caps'; xc: number; D: number; t: number; capW: number; capT: number; webT: number; depthFrac: number };
  sparMat: string; webMat: string; skinMat: string; skinT: number;
  materials: Material[];
  mounts: { edf: MountAllow; batt: MountAllow };
  linkRatio: number;
  status: ProvenanceStatus; source: string;
}

/* ───── requirements ───── */
export interface ManualVerification { status: 'pass' | 'warning' | 'fail' | 'unknown'; evidence: string; date: string }
export interface RequirementsDef { manual: Record<string, ManualVerification>; notes: Record<string, string> }

/* ───── trade studies, uncertainty, variants ───── */
export interface TradeVar { id: string; min: number; max: number; n: number }
export interface TradeDef {
  id: string; name: string; type: 'sweep' | 'map' | 'tornado';
  vars: TradeVar[]; outputs: string[];
  objectives: { out: string; sense: 'max' | 'min' }[];
  constraints: { out: string; op: '<=' | '>='; value: number }[];
}
export interface UncertaintyItem {
  var: string; kind: 'measurement' | 'model' | 'estimate'; mode: 'rel' | 'abs' | 'mac';
  low: number; high: number; basis: string; on: boolean;
}
/** A named copy of the design (everything except project metadata and the variants themselves). */
export interface Variant { id: string; name: string; created: string; note: string; modelVersion: string; design: Record<string, unknown> }
