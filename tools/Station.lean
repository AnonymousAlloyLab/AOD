import Init

/-!
ACGN v3.8, productionLineNew/inv9.  The three reference IDs below are the
survivors of AOD cases 28254, 28284, 28378, 28421 and 28445.

The following correspondence to Alloy was transcribed manually.
 * W contains just Workstation atoms, enumerated by vs, with decidable
   equality and edge membership.  R x y means y in x.succ, or x in succ.y.
 * b and e are the unique elements of begin and end.  They may coincide.
 * Reach R and Strict R model *succ and ^succ restricted to Workstation.
   Acyclic R expresses no (iden & ^succ), equivalently no positive self-path.
   In 2046 the unique member b of begin fixes the outer variable in
   "b in begin and b != w implies w in b.^succ".
 * Sink R x expresses no x.succ and Source R x expresses no succ.x.
   NonEnd R e gives each non-end station exactly one successor.
 * one and lone use ordinary relational multiplicity, with no integer casts.
   No other field, fact or signature occurs in these four formulas.

The proof is over all such finite graphs.  Lean checks the mathematical
equivalences.  The transcription and the connection to the experiment's
candidate IDs are separate from the proof.
-/

namespace Station
set_option autoImplicit false
variable {W : Type} {R : W → W → Prop} {b e x y z : W}

inductive Reach (R : W → W → Prop) : W → W → Prop where
  | refl (x : W) : Reach R x x
  | step {x y z : W} : R x y → Reach R y z → Reach R x z

def Strict (R : W → W → Prop) (x z : W) := ∃ y, R x y ∧ Reach R y z
def Acyclic (R : W → W → Prop) := ∀ x, ¬ Strict R x x
def Sink (R : W → W → Prop) (x : W) := ∀ y, ¬ R x y
def Source (R : W → W → Prop) (x : W) := ∀ y, ¬ R y x
def Lone (R : W → W → Prop) := ∀ x y z, R x y → R x z → y = z
def NonEnd (R : W → W → Prop) (e : W) :=
  ∀ x, x ≠ e → ∃ y, R x y ∧ ∀ z, R x z → y = z

def Oracle (R : W → W → Prop) (b e : W) :=
  NonEnd R e ∧ Sink R e ∧ ∀ x, Reach R b x

def Ref2043 (R : W → W → Prop) (b e : W) :=
  Acyclic R ∧ (∀ x, Reach R b x) ∧ Sink R e ∧ Source R b ∧ Lone R

def Ref2046 (R : W → W → Prop) (b e : W) :=
  (∀ w, w ≠ b → Strict R b w) ∧ Acyclic R ∧ NonEnd R e

def Ref2047 (R : W → W → Prop) (b e : W) :=
  Acyclic R ∧ (∀ x, Sink R x → x = e) ∧ (∀ x, Source R x → x = b) ∧ NonEnd R e

theorem Reach.join (p : Reach R x y) (q : Reach R y z) : Reach R x z := by
  induction p with
  | refl => exact q
  | step h _ ih => exact .step h (ih q)

theorem Reach.last (p : Reach R x y) (h : R y z) : Strict R x z := by
  cases p with
  | refl => exact ⟨z, h, .refl z⟩
  | step k q => exact ⟨_, k, q.join (.step h (.refl z))⟩

theorem Reach.reverse (p : Reach (fun a c => R c a) x y) : Reach R y x := by
  induction p with
  | refl => exact .refl _
  | step h _ ih => exact ih.join (.step h (.refl _))

theorem Acyclic.reverse (h : Acyclic R) : Acyclic (fun a c => R c a) := by
  rintro w ⟨u, uw, p⟩
  exact h w (p.reverse.last uw)

/-- A finite acyclic graph supports induction from successors. A vertex
    removed from the list can never be revisited after taking an edge. -/
theorem fromSuccessors (ha : Acyclic R) (P : W → Prop)
    (step : ∀ v, (∀ u, R v u → P u) → P v) (vs : List W) :
    ∀ v, (∀ u, Reach R v u → u ∈ vs ∨ P u) → P v := by
  induction vs with
  | nil =>
    intro v cover
    rcases cover v (.refl v) with h | h
    · cases h
    · exact h
  | cons a vs ih =>
    intro v cover
    apply ih v
    intro u vu
    rcases cover u vu with member | proved
    · cases member with
      | tail _ m => exact .inl m
      | head =>
        right
        apply step
        intro w edge
        apply ih w
        intro t wt
        rcases cover t (vu.join (.step edge wt)) with mt | pt
        · cases mt with
          | tail _ m => exact .inl m
          | head => exact (ha _ ⟨_, edge, wt⟩).elim
        · exact .inr pt
    · exact .inr proved

/-- A vertex reachable from the start of a deterministic path to a sink
    is itself on the path to that sink. -/
theorem toSink (fn : Lone R) (stop : Sink R e)
    (p : Reach R b x) (q : Reach R b e) : Reach R x e := by
  induction p with
  | refl => exact q
  | step h _ ih =>
    cases q with
    | refl => exact (stop _ h).elim
    | step k rest =>
      cases fn _ _ _ h k
      exact ih rest

theorem noCycle (fn : Lone R) (stop : Sink R e) (p : Reach R x e) :
    ¬ Strict R x x := by
  induction p with
  | refl =>
    rintro ⟨_, h, _⟩
    exact stop _ h
  | step h _ ih =>
    rintro ⟨_, k, q⟩
    cases fn _ _ _ h k
    exact ih stop (q.last h)

variable [DecidableEq W]

theorem Oracle.lone (h : Oracle R b e) : Lone R := by
  intro w u v wu wv
  by_cases eq : w = e
  · exact (h.2.1 u (eq ▸ wu)).elim
  · obtain ⟨_, _, uniq⟩ := h.1 w eq
    exact (uniq u wu).symm.trans (uniq v wv)

theorem Oracle.acyclic (h : Oracle R b e) : Acyclic R := by
  intro v
  exact noCycle h.lone h.2.1 (toSink h.lone h.2.1 (h.2.2 v) (h.2.2 e))

theorem ref2043_iff : Ref2043 R b e ↔ Oracle R b e := by
  constructor
  · rintro ⟨_, all, stop, _, fn⟩
    refine ⟨?_, stop, all⟩
    intro w ne
    cases toSink fn stop (all w) (all e) with
    | refl => exact (ne rfl).elim
    | step h _ => exact ⟨_, h, fun z => fn _ _ z h⟩
  · intro h
    exact ⟨h.acyclic, h.2.2, h.2.1, fun u k => h.acyclic b ((h.2.2 u).last k), h.lone⟩

variable (vs : List W) (covers : ∀ w, w ∈ vs)
include vs covers

/-- Acyclicity and successors outside e force every station to reach e.
    An outgoing edge from e would then close a cycle. -/
theorem onlyEnd (ha : Acyclic R) (total : NonEnd R e) : Sink R e := by
  have toEnd : ∀ w, Reach R w e := by
    have step : ∀ w, (∀ u, R w u → Reach R u e) → Reach R w e := by
      intro w ih
      by_cases eq : w = e
      · cases eq
        exact .refl _
      · obtain ⟨u, wu, _⟩ := total w eq
        exact .step wu (ih u wu)
    exact fun w => fromSuccessors ha (fun v => Reach R v e) step vs w
      (fun u _ => .inl (covers u))
  exact fun u h => ha e ⟨u, h, toEnd u⟩

theorem ref2046_iff : Ref2046 R b e ↔ Oracle R b e := by
  constructor
  · rintro ⟨arrive, ha, total⟩
    refine ⟨total, onlyEnd vs covers ha total, ?_⟩
    intro w
    by_cases eq : w = b
    · cases eq
      exact .refl _
    · obtain ⟨_, k, p⟩ := arrive w eq
      exact .step k p
  · intro h
    refine ⟨?_, h.acyclic, h.1⟩
    intro w ne
    cases h.2.2 w with
    | refl => exact (ne rfl).elim
    | step edge p => exact ⟨_, edge, p⟩

variable [DecidableRel R]

omit [DecidableEq W] in
theorem incoming (w : W) : (∃ u, R u w) ∨ Source R w := by
  suffices (∃ u, R u w) ∨ (∀ u, u ∈ vs → ¬ R u w) from
    this.imp_right fun h u => h u (covers u)
  clear covers
  induction vs with
  | nil => exact .inr (fun _ m => nomatch m)
  | cons a vs ih =>
    by_cases h : R a w
    · exact .inl ⟨a, h⟩
    · rcases ih with yes | no
      · exact .inl yes
      · right
        intro u m
        cases m with
        | head => exact h
        | tail _ hy => exact no u hy

/-- Induct over reversed edges to propagate reachability from the only
    possible source, b. -/
theorem ref2047_iff : Ref2047 R b e ↔ Oracle R b e := by
  constructor
  · rintro ⟨ha, _, origin, total⟩
    refine ⟨total, onlyEnd vs covers ha total, ?_⟩
    have step : ∀ w, (∀ u, R u w → Reach R b u) → Reach R b w := by
      intro w ih
      rcases incoming (R := R) vs covers w with ⟨u, uw⟩ | none
      · exact (ih u uw).join (.step uw (.refl _))
      · cases origin w none
        exact .refl _
    exact fun w => fromSuccessors ha.reverse (Reach R b) step vs w
      (fun u _ => .inl (covers u))
  · intro h
    refine ⟨h.acyclic, ?_, ?_, h.1⟩
    · intro w stop
      by_cases eq : w = e
      · exact eq
      · obtain ⟨u, k, _⟩ := h.1 w eq
        exact (stop u k).elim
    · intro w start
      have noEntry : ∀ v, Reach R b v → Source R v → v = b := by
        clear h
        intro v p
        induction p with
        | refl => exact fun _ => rfl
        | step edge _ ih =>
          intro no
          cases ih no
          exact (no _ edge).elim
      exact noEntry w (h.2.2 w) start

#print axioms ref2043_iff
#print axioms ref2046_iff
#print axioms ref2047_iff
end Station
