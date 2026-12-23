import HttpPolicy

/-!
The HTTP access projection starts with the parsed method and URL path.
It erases validation failures independent of AOD login and records the
session decisions. The inputs known and claimed refer to the early lookup
and the later committed reservation. They need not agree. A provider effect
means dispatch is eligible; invalid input and provider failure remain possible.
An ungated effect imposes no prior login, even on an unknown route or a login
attempt that itself fails a password check.
-/
namespace AOD.Http

theorem generationIff (method path : String) :
    isGeneration method path = true ↔ method = "POST" ∧ path = "/api/explain" := by
  constructor
  · intro h
    unfold isGeneration route at h
    split at h
    · rename_i _ _ selected
      rw [h] at selected
      split at selected
      · split at selected <;> contradiction
      · split at selected
        · rename_i post
          split at selected
          · split at selected <;> contradiction
          · split at selected
            · exact ⟨post, of_decide_eq_true (Route.explanation.inj selected)⟩
            · split at selected <;> contradiction
        · contradiction
    all_goals contradiction
  · rintro ⟨rfl, rfl⟩
    decide

theorem guestIff (method path : String) (hosted claimed : Bool) :
    flow method path hosted false claimed = .denied ↔
      hosted = true ∧ method = "POST" ∧ path = "/api/explain" := by
  rw [← generationIff]
  unfold flow isGeneration
  cases route method path with
  | explanation g => cases g <;> cases hosted <;> cases claimed <;> decide
  | _ => cases hosted <;> cases claimed <;> decide

theorem providerIff (method path : String) (hosted known claimed : Bool) :
    flow method path hosted known claimed = .provider ↔
      method = "POST" ∧ path = "/api/explain" ∧
        (hosted = false ∨ known = true ∧ claimed = true) := by
  rw [← and_assoc, ← generationIff]
  unfold flow isGeneration
  cases route method path with
  | explanation g => cases g <;> cases hosted <;> cases known <;> cases claimed <;> decide
  | _ => cases hosted <;> cases known <;> cases claimed <;> decide

theorem otherUngated (method path : String) (hosted known claimed : Bool)
    (other : ¬ (method = "POST" ∧ path = "/api/explain")) :
    flow method path hosted known claimed = .ungated := by
  rw [← generationIff] at other
  unfold flow
  unfold isGeneration at other
  revert other
  cases route method path with
  | explanation g => cases g <;> simp [gate, permit]
  | _ => intro; rfl

theorem localUngated (method path : String) (known claimed : Bool) :
    flow method path false known claimed ≠ .denied := by
  unfold flow
  cases route method path with
  | explanation g => cases g <;> simp [gate, permit]
  | _ => simp [gate]

theorem routeWitness :
    flow "POST" "/api/explain" true false false = .denied ∧
    flow "POST" "/api/explain" true true false = .denied ∧
    flow "POST" "/api/explain" true true true = .provider ∧
    flow "POST" "/api/explain" false false false = .provider ∧
    flow "POST" "/api/explain/preview" true false false = .ungated ∧
    flow "GET" "/api/explain" true false false = .ungated ∧
    flow "POST" "/api/auth/register" true false false = .ungated ∧
    flow "POST" "/api/analyze" true false false = .ungated ∧
    flow "GET" "/api/download" true false false = .ungated := by decide

end AOD.Http
