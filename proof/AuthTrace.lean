import AuthPolicy

/-!
The trace records committed operations, newest first. Names and tokens are abstract
identifiers. A password is an equivalence class under the trusted password check.
A registration carries the outcome of checking the configured answer. Time can
advance by any number of seconds. Every history starts with an empty database.
No bound on trace length or account count is used.

The model assumes atomic database transitions and fresh session identifiers.
The ghost field 'used' records freshness even after deletion. Expired rows may be
retained because their identifiers are never reused and the clock never rewinds.
-/
namespace AOD

theorem sessionLifetime : lifetime = 43200 := by rfl

inductive Method where
  | register (answerOK : Bool)
  | login

structure Attempt where
  user : Nat
  password : Nat
  token : Nat
  method : Method

inductive Event where
  | issue (req : Attempt)
  | logout (token : Nat)
  | advance (seconds : Nat)

structure Session where
  user : Nat
  start : Nat

structure Store where
  now : Nat := 0
  users : Nat → Option Nat := fun _ => none
  sessions : Nat → Option Session := fun _ => none
  used : Nat → Bool := fun _ => false

def Store.accept (s : Store) (r : Attempt) : Bool :=
  !s.used r.token &&
    match r.method with
    | .register ok => canRegister ok (s.users r.user).isNone
    | .login => canLogin (s.users r.user).isSome (decide ((s.users r.user).getD 0 = r.password))

def Store.next (s : Store) : Event → Store
  | .advance n => { s with now := s.now + n }
  | .logout t => { s with sessions := fun k => if k = t then none else s.sessions k }
  | .issue r =>
    if s.accept r then
      { s with
        users := match r.method with
          | .register _ => fun u => if u = r.user then some r.password else s.users u
          | .login => s.users
        sessions := fun k => if k = r.token then some ⟨r.user, s.now⟩ else s.sessions k
        used := fun k => if k = r.token then true else s.used k }
    else s

def runTrace : List Event → Store
  | [] => {}
  | e :: h => (runTrace h).next e

def Store.active (s : Store) (t : Nat) : Bool :=
  let row := s.sessions t
  live row.isSome s.now ((row.map fun g => g.start + lifetime).getD 0)

/-- The authorization check at claim time. Other controls can deny a request.
An already authorized in-flight request need not be recalled by a later logout. -/
def allowed (h : List Event) (hosted generating : Bool) (token : Nat) (quotaOK : Bool) : Bool :=
  permit hosted generating ((runTrace h).active token && quotaOK)

theorem acceptedExactly (s : Store) (r : Attempt) :
    s.accept r = true ↔
      s.used r.token = false ∧
        ((r.method = .register true ∧ s.users r.user = none) ∨
         (r.method = .login ∧ s.users r.user = some r.password)) := by
  cases hm : r.method <;> cases hu : s.users r.user <;>
    simp [Store.accept, hm, hu, canRegister, canLogin]

/-- Find an actual successful registration and its immediately preceding state. -/
def Registered (h : List Event) (user password : Nat) : Prop :=
  ∃ later prior r, h = later ++ Event.issue r :: prior ∧
    r.user = user ∧ r.password = password ∧ r.method = .register true ∧
    (runTrace prior).users user = none ∧ (runTrace prior).used r.token = false

private theorem Registered.extend {h : List Event} {u p : Nat} (e : Event)
    (hr : Registered h u p) : Registered (e :: h) u p := by
  obtain ⟨later, prior, r, rfl, rest⟩ := hr
  exact ⟨e :: later, prior, r, rfl, rest⟩

theorem accountOrigin (h : List Event) (u p : Nat) (hu : (runTrace h).users u = some p) :
    Registered h u p := by
  induction h with
  | nil => simp [runTrace] at hu
  | cons e h ih =>
    cases e with
    | advance n => exact (ih hu).extend _
    | logout t => exact (ih hu).extend _
    | issue r =>
      simp only [runTrace, Store.next] at hu
      split at hu
      · rename_i accept
        obtain ⟨fresh, valid⟩ := (acceptedExactly _ _).mp accept
        rcases valid with ⟨reg, unused⟩ | ⟨login, _⟩
        · by_cases same : u = r.user
          · subst u
            simp [reg] at hu
            exact ⟨[], h, r, rfl, rfl, hu, reg, unused, fresh⟩
          · simp [reg, same] at hu
            exact (ih hu).extend _
        · simp [login] at hu
          exact (ih hu).extend _
      · exact (ih hu).extend _

/-- A credentialed issuance for this exact token and owner, with no later revocation.
For login, the earlier registration must have accepted precisely this password. -/
def Issued (h : List Event) (t : Nat) (g : Session) : Prop :=
  ∃ later prior r, h = later ++ Event.issue r :: prior ∧
    Event.logout t ∉ later ∧ r.token = t ∧ r.user = g.user ∧
    (runTrace prior).now = g.start ∧ (runTrace prior).used t = false ∧
      ((r.method = .register true ∧ (runTrace prior).users g.user = none) ∨
       (r.method = .login ∧ (runTrace prior).users g.user = some r.password ∧
        Registered prior g.user r.password))

private theorem Issued.extend {h : List Event} {t : Nat} {g : Session}
    (e : Event) (hne : Event.logout t ≠ e) (hi : Issued h t g) : Issued (e :: h) t g := by
  obtain ⟨later, prior, r, rfl, safe, rest⟩ := hi
  exact ⟨e :: later, prior, r, rfl, by simp [hne, safe], rest⟩

theorem sessionOrigin (h : List Event) (t : Nat) (g : Session)
    (hg : (runTrace h).sessions t = some g) :
    (runTrace h).used t = true ∧ Issued h t g := by
  induction h with
  | nil => simp [runTrace] at hg
  | cons e h ih =>
    cases e with
    | advance n =>
      obtain ⟨spent, old⟩ := ih hg
      exact ⟨spent, old.extend _ (by simp)⟩
    | logout token =>
      by_cases same : t = token
      · simp [runTrace, Store.next, same] at hg
      · simp [runTrace, Store.next, same] at hg
        obtain ⟨spent, old⟩ := ih hg
        exact ⟨spent, old.extend _ (by simp [same])⟩
    | issue r =>
      by_cases accept : (runTrace h).accept r = true
      · by_cases same : t = r.token
        · subst t
          simp [runTrace, Store.next, accept] at hg
          subst g
          obtain ⟨fresh, valid⟩ := (acceptedExactly _ _).mp accept
          refine ⟨by simp [runTrace, Store.next, accept], [], h, r, rfl, by simp,
                  rfl, rfl, rfl, fresh, ?_⟩
          rcases valid with reg | ⟨login, account⟩
          · exact .inl reg
          · exact .inr ⟨login, account, accountOrigin _ _ _ account⟩
        · simp [runTrace, Store.next, accept, same] at hg
          obtain ⟨spent, old⟩ := ih hg
          exact ⟨by simp [runTrace, Store.next, accept, same, spent], old.extend _ (by simp)⟩
      · simp [runTrace, Store.next, accept] at hg
        obtain ⟨spent, old⟩ := ih hg
        exact ⟨by simp [runTrace, Store.next, accept, spent], old.extend _ (by simp)⟩

theorem publicPermitOrigin (h : List Event) (t : Nat) (quotaOK : Bool)
    (ok : allowed h true true t quotaOK = true) :
    quotaOK = true ∧ ∃ g, (runTrace h).sessions t = some g ∧
      (runTrace h).now < g.start + lifetime ∧ Issued h t g := by
  cases hg : (runTrace h).sessions t with
  | none => simp [allowed, permit, Store.active, live, hg] at ok
  | some g =>
    simp [allowed, permit, Store.active, live, hg] at ok
    exact ⟨ok.2, g, rfl, ok.1, (sessionOrigin h t g hg).2⟩

theorem publicPermitIff (h : List Event) (t : Nat) (quotaOK : Bool) :
    allowed h true true t quotaOK = true ↔
      quotaOK = true ∧ ∃ g, (runTrace h).sessions t = some g ∧
        (runTrace h).now < g.start + lifetime ∧ Issued h t g := by
  refine ⟨publicPermitOrigin h t quotaOK, ?_⟩
  rintro ⟨rfl, g, hg, lt, _⟩
  simp [allowed, permit, Store.active, live, hg, lt]

/-- This identifier has been used and all its rows are expired or absent. -/
private def Retired (s : Store) (t : Nat) : Prop :=
  s.used t = true ∧ ∀ g, s.sessions t = some g → g.start + lifetime ≤ s.now

private theorem Retired.step {s : Store} {t : Nat} (e : Event)
    (dead : Retired s t) : Retired (s.next e) t := by
  obtain ⟨spent, expired⟩ := dead
  cases e with
  | advance n =>
    exact ⟨spent, fun g hg => Nat.le_trans (expired g hg) (Nat.le_add_right s.now n)⟩
  | logout tok =>
    by_cases same : t = tok
    · simp [Retired, Store.next, ← same, spent]
    · simp [Retired, Store.next, same, spent]
      exact expired
  | issue r =>
    by_cases accept : s.accept r = true
    · have diff : t ≠ r.token := by
        intro eq
        have fresh := ((acceptedExactly _ _).mp accept).1
        simp [← eq, spent] at fresh
      simp [Retired, Store.next, accept, diff, spent]
      exact expired
    · simp [Retired, Store.next, accept, spent]
      exact expired

private theorem retiredDenied {h : List Event} {t : Nat} (dead : Retired (runTrace h) t)
    (future : List Event) (quotaOK : Bool) : allowed (future ++ h) true true t quotaOK = false := by
  have still : Retired (runTrace (future ++ h)) t := by
    induction future with
    | nil => exact dead
    | cons e _ ih => exact ih.step e
  cases ok : allowed (future ++ h) true true t quotaOK with
  | false => rfl
  | true =>
    obtain ⟨_, g, hg, lt, _⟩ := publicPermitOrigin _ _ _ ok
    exact False.elim ((Nat.not_lt_of_ge (still.2 g hg)) lt)

theorem logoutFinal {h : List Event} {t : Nat} {g : Session}
    (hg : (runTrace h).sessions t = some g) (future : List Event) (quotaOK : Bool) :
    allowed (future ++ Event.logout t :: h) true true t quotaOK = false := by
  apply retiredDenied _ future quotaOK
  exact ⟨(sessionOrigin _ _ _ hg).1, by simp [runTrace, Store.next]⟩

theorem expiryFinal {h : List Event} {t : Nat} {g : Session}
    (hg : (runTrace h).sessions t = some g) (expired : g.start + lifetime ≤ (runTrace h).now)
    (future : List Event) (quotaOK : Bool) :
    allowed (future ++ h) true true t quotaOK = false := by
  apply retiredDenied _ future quotaOK
  exact ⟨(sessionOrigin _ _ _ hg).1, by simp [hg, expired]⟩

theorem previewOpen (h : List Event) (hosted : Bool) (t : Nat) (quotaOK : Bool) :
    allowed h hosted false t quotaOK = true := by simp [allowed, permit]

theorem localOpen (h : List Event) (t : Nat) (quotaOK : Bool) :
    allowed h false true t quotaOK = true := by simp [allowed, permit]

theorem permitWitness :
    allowed [.issue ⟨1, 2, 3, .register true⟩] true true 3 true = true ∧
    allowed [.issue ⟨1, 2, 4, .login⟩, .logout 3, .issue ⟨1, 2, 3, .register true⟩]
      true true 4 true = true := by decide

theorem denialWitness :
    allowed [.issue ⟨1, 2, 3, .register false⟩] true true 3 true = false ∧
    allowed [.issue ⟨1, 0, 3, .login⟩] true true 3 true = false ∧
    allowed [.issue ⟨1, 0, 4, .login⟩, .issue ⟨1, 2, 3, .register true⟩] true true 4 true = false ∧
    allowed [.logout 3, .issue ⟨1, 2, 3, .register true⟩] true true 3 true = false ∧
    allowed [.advance 43200, .issue ⟨1, 2, 3, .register true⟩] true true 3 true = false := by decide

end AOD
