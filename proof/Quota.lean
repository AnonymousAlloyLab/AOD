import AuthPolicy

/-!
Account-level quota at the reservation point. Each step is one serialized
transaction against the same account row. Session labels can repeat or vary
arbitrarily. The lookup supplies whether that session belongs to this account
and its expiration. An accepted request consumes a slot even if its provider
later fails. A trace fixes one positive daily limit and one UTC day.
-/
namespace AOD.Quota

structure Row where
  day : Int
  used : Nat
  deriving DecidableEq

structure Request where
  session : Nat
  found : Bool
  now : Nat
  expires : Nat
  deriving DecidableEq

def Request.day (q : Request) : Nat := q.now / 86400

def usage (d : Nat) (r : Row) : Nat :=
  if r.day = ↑d then r.used else 0

def grants (limit : Nat) (r : Row) (q : Request) : Bool :=
  live q.found q.now q.expires && quotaOK (decide (r.day = ↑q.day)) r.used limit

def advance (limit : Nat) (r : Row) (q : Request) : Row :=
  if grants limit r q then ⟨↑q.day, nextUse (decide (r.day = ↑q.day)) r.used⟩ else r

/-- The second component records accepted requests in chronological order. -/
def run (limit : Nat) (r : Row) : List Request → Row × List Request
  | [] => (r, [])
  | q :: qs =>
    let rest := run limit (advance limit r q) qs
    (rest.1, if grants limit r q then q :: rest.2 else rest.2)

variable {limit d : Nat} {r : Row} {q : Request} {qs : List Request}

theorem grants_iff (positive : 0 < limit) :
    grants limit r q = true ↔ q.found = true ∧ q.now < q.expires ∧ usage q.day r < limit := by
  by_cases h : r.day = ↑q.day <;>
    simp [grants, live, quotaOK, usage, h, positive, and_assoc]

theorem denial_preserves (denied : grants limit r q = false) : advance limit r q = r := by
  simp [advance, denied]

theorem first_grant_resets (other : r.day ≠ ↑q.day) (valid : live q.found q.now q.expires = true) :
    advance limit r q = ⟨↑q.day, 1⟩ := by
  simp [advance, grants, quotaOK, nextUse, other, valid]

theorem grant_increments (accepted : grants limit r q = true) :
    usage q.day (advance limit r q) = usage q.day r + 1 := by
  by_cases h : r.day = ↑q.day <;> simp [advance, accepted, usage, nextUse, h]

/-- No restriction on trace length or initial counter. An excessive initial
counter, e.g. after lowering a limit, leaves no room for further grants. -/
theorem reservations (positive : 0 < limit) (today : ∀ c ∈ qs, Request.day c = d) :
    usage d (run limit r qs).1 = usage d r + (run limit r qs).2.length ∧
    (run limit r qs).2.length ≤ limit - usage d r := by
  induction qs generalizing r with
  | nil => simp [run]
  | cons c cs ih =>
    have hc := today c (by simp)
    have tail := ih (r := advance limit r c) (fun x h => today x (List.mem_cons_of_mem c h))
    cases accepted : grants limit r c with
    | false =>
      rw [denial_preserves accepted] at tail
      simpa [run, accepted, denial_preserves accepted] using tail
    | true =>
      have count := grant_increments accepted
      have slot := ((grants_iff positive).mp accepted).2.2
      rw [hc] at count slot
      simp only [run, accepted, ite_true, List.length_cons]
      rw [count] at tail
      constructor
      · rw [tail.1, Nat.add_right_comm, Nat.add_assoc]
      · rw [Nat.le_sub_iff_add_le (Nat.le_of_lt slot), Nat.add_right_comm, Nat.add_assoc]
        exact (Nat.le_sub_iff_add_le (Nat.succ_le_of_lt slot)).mp tail.2

theorem day_bound (positive : 0 < limit) (today : ∀ c ∈ qs, Request.day c = d) :
    (run limit r qs).2.length ≤ limit := by
  exact Nat.le_trans (reservations (r := r) positive today).2 (Nat.sub_le _ _)

theorem no_session_bypass (positive : 0 < limit) (today : ∀ c ∈ qs, Request.day c = d)
    (full : limit ≤ usage d r) : run limit r qs = (r, []) := by
  induction qs with
  | nil => rfl
  | cons c cs ih =>
    have hc := today c (by simp)
    have denied : grants limit r c = false := by
      apply Bool.eq_false_iff.mpr
      intro accepted
      have slot := ((grants_iff positive).mp accepted).2.2
      rw [hc] at slot
      exact Nat.not_lt_of_ge full slot
    have tail := ih (fun x h => today x (List.mem_cons_of_mem c h))
    simp [run, denied, denial_preserves denied, tail]

theorem accepted_live (positive : 0 < limit) (mem : q ∈ (run limit r qs).2) :
    q ∈ qs ∧ q.found = true ∧ q.now < q.expires := by
  induction qs generalizing r with
  | nil => simp [run] at mem
  | cons c cs ih =>
    cases accepted : grants limit r c with
    | false =>
      simp only [run, accepted, Bool.false_eq_true, ite_false] at mem
      exact ⟨List.mem_cons_of_mem c (ih mem).1, (ih mem).2⟩
    | true =>
      simp only [run, accepted, ite_true, List.mem_cons] at mem
      rcases mem with rfl | tail
      · have valid := (grants_iff positive).mp accepted
        exact ⟨by simp, valid.1, valid.2.1⟩
      · exact ⟨List.mem_cons_of_mem c (ih tail).1, (ih tail).2⟩

/-- A denial for an expired session, two grants on separate sessions and a
third live session denied because both slots have already been consumed. -/
theorem two_sessions_witness :
    run 2 ⟨-1, 0⟩ [⟨0, true, 1, 1⟩, ⟨1, true, 2, 20⟩, ⟨2, true, 3, 20⟩, ⟨3, true, 4, 20⟩] =
    (⟨0, 2⟩, [⟨1, true, 2, 20⟩, ⟨2, true, 3, 20⟩]) := by decide

end AOD.Quota
