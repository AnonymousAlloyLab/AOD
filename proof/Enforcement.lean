import AuthTrace
import Quota

namespace AOD

-- Independent specifications of the extracted decisions.
theorem registrationRule (answer fresh : Bool) :
    canRegister answer fresh = true ↔ answer = true ∧ fresh = true := by
  simp [canRegister]

theorem loginRule (known correct : Bool) :
    canLogin known correct = true ↔ known = true ∧ correct = true := by
  simp [canLogin]

theorem sessionRule (found : Bool) (now deadline : Nat) :
    live found now deadline = true ↔ found = true ∧ now < deadline := by
  simp [live]

theorem quotaRule (same : Bool) (used limit : Nat) (positive : 0 < limit) :
    quotaOK same used limit = true ↔ (if same then used else 0) < limit := by
  cases same <;> simp [quotaOK, positive]

theorem usageRule (same : Bool) (used : Nat) :
    nextUse same used = (if same then used else 0) + 1 := by
  cases same <;> rfl

theorem accessRule (hosted generate claimed : Bool) :
    permit hosted generate claimed = false ↔
    hosted = true ∧ generate = true ∧ claimed = false := by
  cases hosted <;> cases generate <;> cases claimed <;> decide

-- Connect the exact session in a reachable history to a quota reservation
-- on its owner's account row. The session lookup and row read share a clock.
def request (s : Store) (token : Nat) : Quota.Request :=
  let row := s.sessions token
  ⟨token, row.isSome, s.now, (row.map fun g => g.start + lifetime).getD 0⟩

def publicSend (h : List Event) (token : Nat) (r : Quota.Row) (limit : Nat) : Bool :=
  permit true true (Quota.grants limit r (request (runTrace h) token))

theorem publicSendIff (h : List Event) (token : Nat) (r : Quota.Row) (limit : Nat)
    (positive : 0 < limit) :
    publicSend h token r limit = true ↔
      Quota.usage ((runTrace h).now / 86400) r < limit ∧
      ∃ g, (runTrace h).sessions token = some g ∧
        (runTrace h).now < g.start + 43200 ∧ Issued h token g := by
  let ok := quotaOK (decide (r.day = ↑((runTrace h).now / 86400))) r.used limit
  change allowed h true true token ok = true ↔ _
  rw [publicPermitIff]
  simp [ok, quotaRule _ _ _ positive, Quota.usage, sessionLifetime]

theorem sendWitness :
    publicSend [.issue ⟨4, 8, 2, .register true⟩] 2 ⟨-1, 0⟩ 2 = true ∧
    publicSend [.issue ⟨4, 8, 2, .register true⟩] 2 ⟨0, 2⟩ 2 = false := by decide

end AOD
