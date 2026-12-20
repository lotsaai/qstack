// The bounded instance for `quint run` and `quint verify`: three participants. A result here is checked, not proved.
// Avoid Lean 4 keywords like `instance` for the module name: Veil emits `end <module>`, which fails Lean elaboration.
module two_phase_commit_3 {
  import props(participants = Set("p1", "p2", "p3")).* from "./props"
}
