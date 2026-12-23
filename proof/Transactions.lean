import Enforcement
import SqlPolicy

/-! Interpret the extracted SQL programs on the keyed relations used by AOD.
A token denotes its canonical digest and a password its comparison class.
The clock in a transaction is the single time sample taken after BEGIN IMMEDIATE.
Only a successful context exit can publish staged changes. -/
namespace AOD.Sql

abbrev History := List Event

-- Password rows are immutable once inserted. Login may read on an earlier
-- connection and finish checking the password while other writers commit.
theorem credentialsStable {h : History} {u p : Nat}
    (row : (runTrace h).users u = some p) (later : History) :
    (runTrace (later ++ h)).users u = some p := by
  induction later with
  | nil => exact row
  | cons e tail ih =>
    cases e with
    | advance | logout => exact ih
    | issue a =>
      simp only [List.cons_append, runTrace, Store.next]
      split
      · rename_i ok
        rcases ((acceptedExactly _ _).mp ok).2 with ⟨reg, unused⟩ | ⟨login, _⟩
        · have diff : u ≠ a.user := by
            intro eq
            rw [← eq, ih] at unused
            contradiction
          simp [reg, diff, ih]
        · simp [login, ih]
      · exact ih

-- Reconstruct the sessions relation including the DELETE at issuance.
-- runTrace is the logical history, which retains rows after expiry.
def rows : History → Nat → Option Session
  | [], _ => none
  | .advance _ :: h, t => rows h t
  | .logout k :: h, t => if t = k then none else rows h t
  | .issue a :: h, t =>
    let s := runTrace h
    if s.accept a then
      if t = a.token then some ⟨a.user, s.now⟩
      else (rows h t).filter fun g => decide (s.now < g.start + lifetime)
    else rows h t

private theorem physical (h : History) (t : Nat) :
    rows h t = (runTrace h).sessions t ∨
    (rows h t = none ∧ ∀ g, (runTrace h).sessions t = some g →
      g.start + lifetime ≤ (runTrace h).now) := by
  induction h with
  | nil => exact .inl rfl
  | cons e h ih =>
    cases e with
    | advance n =>
      rcases ih with same | ⟨gone, old⟩
      · exact .inl same
      · exact .inr ⟨gone, fun g hg => Nat.le_trans (old g hg) (Nat.le_add_right _ n)⟩
    | logout k =>
      by_cases eq : t = k
      · exact .inl (by simp [rows, runTrace, Store.next, eq])
      · simpa [rows, runTrace, Store.next, eq] using ih
    | issue a =>
      by_cases ok : (runTrace h).accept a = true
      · by_cases eq : t = a.token
        · exact .inl (by simp [rows, runTrace, Store.next, ok, eq])
        simp only [rows, runTrace, Store.next, ok, ite_true, eq, ite_false]
        rcases ih with same | ⟨gone, old⟩
        · rw [same]
          cases (runTrace h).sessions t with
          | none => exact .inl rfl
          | some g =>
            by_cases valid : (runTrace h).now < g.start + lifetime
            · exact .inl (by simp [valid])
            · exact .inr ⟨by simp [Nat.le_of_not_lt valid], by simpa using Nat.le_of_not_lt valid⟩
        · exact .inr ⟨by simp [gone], old⟩
      · simpa [rows, runTrace, Store.next, ok] using ih

def lookup (ops : List Op) (h : History) (t : Nat) : Option Nat :=
  if ops = [.clock, .readSession, .requireLive] then
    let row := rows h t
    if live row.isSome (runTrace h).now ((row.map fun g => g.start + lifetime).getD 0)
    then row.map Session.user else none
  else none

theorem lookupIff (h : History) (t u : Nat) :
    lookup userOps h t = some u ↔ ∃ g, (runTrace h).sessions t = some g ∧
      g.user = u ∧ (runTrace h).now < g.start + 43200 := by
  rcases physical h t with same | ⟨gone, old⟩
  · cases hg : (runTrace h).sessions t with
    | none => simp [lookup, userOps, same, hg, live]
    | some g =>
      by_cases good : (runTrace h).now < g.start + lifetime <;>
        simp [lookup, userOps, same, hg, live, ← sessionLifetime, good]
  · simp only [lookup, userOps, gone, live]
    constructor
    · intro hn; contradiction
    · rintro ⟨g, hg, _, lt⟩
      exact False.elim ((Nat.not_lt_of_ge (old g hg)) lt)

private theorem hasAccount {h : History} {t : Nat} {g : Session}
    (hg : (runTrace h).sessions t = some g) : (runTrace h).users g.user ≠ none := by
  obtain ⟨later, prior, r, rfl, _, tok, owner, _, fresh, valid⟩ := (sessionOrigin h t g hg).2
  have row : (runTrace (.issue r :: prior)).users g.user = some r.password := by
    rcases valid with ⟨reg, unused⟩ | ⟨login, account, _⟩
    · simp [runTrace, Store.next, reg, owner, unused, Store.accept, canRegister, tok, fresh]
    · simp [runTrace, Store.next, login, owner, account, Store.accept, tok, fresh, canLogin]
  rw [credentialsStable row later]
  simp

-- The authenticated owner comes from SELECT name,expires ... WHERE digest=?.
-- No caller-supplied user ID or previously read quota is accepted.
structure Db where
  history : History := []
  counts : Nat → Quota.Row := fun _ => ⟨-1, 0⟩

def Db.today (db : Db) := (runTrace db.history).now / 86400

structure Update where
  owner : Nat
  value : Quota.Row
  deriving DecidableEq

def Db.write (db : Db) (w : Update) : Db :=
  {db with counts := fun u => if u = w.owner then w.value else db.counts u}

def stage (ops : List Op) (db : Db) (t limit : Nat) : Option Update := do
  guard (ops.take 1 = [.beginImmediate])
  let rest := ops.drop 1
  let u ← lookup (rest.take 3) db.history t
  guard (rest.drop 3 = [.readQuota, .requireQuota, .updateQuota, .commit])
  guard ((runTrace db.history).users u).isSome
  let r := db.counts u
  let same := decide (r.day = ↑db.today)
  guard (quotaOK same r.used limit)
  return ⟨u, ↑db.today, nextUse same r.used⟩

-- The SQL counter delta and the earlier abstract policy are both consequences
-- of evaluating the extracted plan. Even a stale positive preview is irrelevant.
theorem claimIff (db : Db) (t limit : Nat) (pos : 0 < limit) (w : Update) :
    stage claimOps db t limit = some w ↔
      publicSend db.history t (db.counts w.owner) limit = true ∧
      lookup userOps db.history t = some w.owner ∧
      w.value = ⟨↑db.today, Quota.usage db.today (db.counts w.owner) + 1⟩ := by
  unfold stage
  change (do
    let u ← lookup userOps db.history t
    guard ((runTrace db.history).users u).isSome
    let r := db.counts u
    let same := decide (r.day = ↑db.today)
    guard (quotaOK same r.used limit)
    pure (Update.mk u ⟨↑db.today, nextUse same r.used⟩)) = some w ↔ _
  cases hu : lookup userOps db.history t with
  | none => simp
  | some u =>
    obtain ⟨g, hg, owner, lt⟩ := (lookupIff _ _ _).mp hu
    have existsUser : ((runTrace db.history).users u).isSome = true := by
      rw [← owner, Option.isSome_iff_ne_none]
      exact hasAccount hg
    have exactSend : publicSend db.history t (db.counts u) limit = true ↔
        Quota.usage db.today (db.counts u) < limit := by
      rw [publicSendIff _ _ _ _ pos]
      exact ⟨And.left, fun h => ⟨h,g,hg,lt,(sessionOrigin _ _ _ hg).2⟩⟩
    rcases w with ⟨v,value⟩
    have slot : publicSend db.history t (db.counts u) limit = true ↔
        quotaOK (decide ((db.counts u).day = ↑db.today)) (db.counts u).used limit = true := by
      rw [exactSend, quotaRule _ _ _ pos]
      simp [Quota.usage]
    by_cases eq : u = v
    · subst v
      cases q : quotaOK (decide ((db.counts u).day = ↑db.today)) (db.counts u).used limit <;>
        simp [existsUser, guard, slot, q, failure, usageRule, Quota.usage]
      exact eq_comm
    · cases q : quotaOK (decide ((db.counts u).day = ↑db.today)) (db.counts u).used limit <;>
        simp [existsUser, guard, eq, q, failure]


-- A login read can precede acquisition of the writer lock. The SQL projection
-- uses the value read, rather than an assumption of a fresh read on commit.
def issue (ops : List Op) (h seen : History) (a : Attempt) : Bool :=
  let insert := !(runTrace h).used a.token
  match a.method with
  | .register answer =>
    decide (ops = [.requireAnswer, .beginImmediate, .insertUser, .requireRegistration,
                   .clock, .deleteExpired, .insertSession, .commit]) &&
    answer && canRegister answer ((runTrace h).users a.user).isNone && insert
  | .login =>
    let row := (runTrace seen).users a.user
    decide (ops = [.readPassword, .requireLogin, .beginImmediate,
                   .clock, .deleteExpired, .insertSession, .commit]) &&
    canLogin row.isSome (decide (row.getD 0 = a.password)) && insert

theorem registerIff (h : History) (u p t : Nat) (answer : Bool) :
    issue registerOps h h ⟨u,p,t,.register answer⟩ = true ↔
      answer = true ∧ (runTrace h).users u = none ∧ (runTrace h).used t = false := by
  simp [issue, registerOps, canRegister, and_assoc]

theorem loginIff (h seen : History) (u p t : Nat) :
    issue loginOps h seen ⟨u,p,t,.login⟩ = true ↔
      (runTrace seen).users u = some p ∧ (runTrace h).used t = false := by
  cases row : (runTrace seen).users u <;> simp [issue, loginOps, canLogin, row]

theorem loginAfterWrites (seen later : History) (u p t : Nat)
    (ok : issue loginOps (later ++ seen) seen ⟨u,p,t,.login⟩ = true) :
    (runTrace (later ++ seen)).accept ⟨u,p,t,.login⟩ = true := by
  obtain ⟨row, fresh⟩ := (loginIff _ _ _ _ _).mp ok
  exact (acceptedExactly _ _).mpr ⟨fresh, .inr ⟨rfl, credentialsStable row later⟩⟩

def revoke (ops : List Op) (h : History) (t : Nat) : History :=
  if ops = [.beginImmediate, .deleteSession, .commit] then .logout t :: h else h

theorem logoutDeletes (h : History) (t k : Nat) :
    rows (revoke logoutOps h t) k = if k = t then none else rows h k := by rfl

theorem sqlWitness :
    let db : Db := {history := [.issue ⟨1,2,3,.register true⟩]}
    stage claimOps db 3 1 = some ⟨1,0,1⟩ ∧
    stage claimOps (db.write ⟨1,0,1⟩) 3 1 = none ∧
    stage claimOps {db with history := revoke logoutOps db.history 3} 3 1 = none := by decide

end AOD.Sql
