import Transactions
import Routes

/-! Public-mode schedules. One writer holds a private snapshot between
BEGIN IMMEDIATE and context exit. Work outside the write transaction can
interleave freely. A login may read any earlier committed prefix, and the
early HTTP check can even give a stale positive answer. The next clock
sample may advance by any number of seconds between writer snapshots.
A ticket is a ghost record of one dispatchable invocation, never a cookie.
-/
namespace AOD.Concurrent
open Sql

structure Request where
  method : String
  path : String
  token : Nat
  early : Bool

structure Ticket where
  request : Request
  before : Db
  owner : Nat

def Ticket.authorized (a : Ticket) (limit : Nat) : Prop :=
  a.request.method = "POST" ∧ a.request.path = "/api/explain" ∧ a.request.early = true ∧
  Quota.usage a.before.today (a.before.counts a.owner) < limit ∧
  ∃ g, (runTrace a.before.history).sessions a.request.token = some g ∧
    g.user = a.owner ∧ (runTrace a.before.history).now < g.start + 43200 ∧
    Issued a.before.history a.request.token g

-- Only a successful transaction exit returns an owner to the second guard.
-- This decision is conditional on ordinary request validation succeeding.
def dispatch (db : Db) (r : Request) (limit : Nat) (committed : Bool) : Http.Effect :=
  Http.flow r.method r.path true r.early
    (committed && (stage claimOps db r.token limit).isSome)

theorem publicDispatchIff (db : Db) (r : Request) (limit : Nat) (pos : 0 < limit)
    (committed : Bool) :
    dispatch db r limit committed = .provider ↔
      committed = true ∧ ∃ u, Ticket.authorized ⟨r,db,u⟩ limit := by
  simp only [dispatch, Http.providerIff, Bool.and_eq_true, Option.isSome_iff_exists]
  constructor
  · rintro ⟨post,path,ok⟩
    obtain ⟨early,done,w,staged⟩ := ok.resolve_left (by decide)
    obtain ⟨valid,own,_⟩ := (claimIff _ _ _ pos _).mp staged
    obtain ⟨g,hg,owner,lt⟩ := (lookupIff _ _ _).mp own
    exact ⟨done,w.owner,post,path,early,((publicSendIff _ _ _ _ pos).mp valid).1,
      g,hg,owner,lt,(sessionOrigin _ _ _ hg).2⟩
  · rintro ⟨done,u,post,path,early,room,g,hg,owner,lt,origin⟩
    let w : Update := ⟨u,↑db.today,Quota.usage db.today (db.counts u) + 1⟩
    refine ⟨post,path,.inr ⟨early,done,w,(claimIff _ _ _ pos _).mpr ⟨?_,?_,rfl⟩⟩⟩
    · exact (publicSendIff _ _ _ _ pos).mpr ⟨room,g,hg,lt,origin⟩
    · exact (lookupIff _ _ _).mpr ⟨g,hg,owner,lt⟩

def DbStep (db : Db) (e : Event) : Db := {db with history := e :: db.history}

-- A successful transaction's private writes. Failed validation, denied
-- statements and BUSY have no effect on the committed state.
inductive Change where
  | account (e : Event)
  | claim (r : Request) (w : Update)

inductive Prepared (limit : Nat) (db : Db) : Change → Prop where
  | register (u p t : Nat) (answer : Bool)
      (ok : issue registerOps db.history db.history ⟨u,p,t,.register answer⟩ = true) :
      Prepared limit db (.account (.issue ⟨u,p,t,.register answer⟩))
  | login (u p t : Nat) (seen later : History) (snapshot : db.history = later ++ seen)
      (ok : issue loginOps db.history seen ⟨u,p,t,.login⟩ = true) :
      Prepared limit db (.account (.issue ⟨u,p,t,.login⟩))
  | logout (t : Nat) :
      Prepared limit db (.account (.logout t))
  | claim (r : Request) (w : Update)
      (staged : stage claimOps db r.token limit = some w)
      (route : dispatch db r limit true = .provider) :
      Prepared limit db (.claim r w)

def Change.apply (c : Change) (db : Db) : Db :=
  match c with
  | .account (.logout t) => {db with history := revoke logoutOps db.history t}
  | .account (.issue a) => DbStep db (.issue a)
  | .account (.advance n) => DbStep db (.advance n)
  | .claim _ w => db.write w

def Change.publish (c : Change) (db : Db) : List Ticket :=
  match c with
  | .account _ => []
  | .claim r w => [⟨r,db,w.owner⟩]

theorem committedIssue {limit : Nat} {db : Db} {a : Attempt}
    (prepared : Prepared limit db (.account (.issue a))) :
    (runTrace db.history).accept a = true := by
  cases prepared with
  | register u p t answer ok =>
    obtain ⟨ans, unused, fresh⟩ := (registerIff _ _ _ _ _).mp ok
    subst answer
    exact (acceptedExactly _ _).mpr ⟨fresh, .inl ⟨rfl, unused⟩⟩
  | login u p t seen later snapshot ok =>
    rw [snapshot] at ok ⊢
    exact loginAfterWrites _ _ _ _ _ ok

private theorem claimSafe {limit : Nat} {db : Db} {r : Request} {w : Update}
    (pos : 0 < limit) (prepared : Prepared limit db (.claim r w)) :
    Ticket.authorized ⟨r,db,w.owner⟩ limit ∧
    w.value = ⟨↑db.today, Quota.usage db.today (db.counts w.owner) + 1⟩ := by
  cases prepared with
  | claim _ _ staged route =>
    obtain ⟨_,u,safe⟩ := (publicDispatchIff _ _ _ pos _).mp route
    obtain ⟨_,own,value⟩ := (claimIff _ _ _ pos _).mp staged
    obtain ⟨g,hg,owner,lt,_⟩ := safe.2.2.2.2
    have eq : w.owner = u := Option.some.inj (own.symm.trans ((lookupIff _ _ _).mpr ⟨g,hg,owner,lt⟩))
    subst u
    exact ⟨safe,value⟩

inductive Writer where
  | idle
  | locked (snapshot : Db)
  | staged (snapshot : Db) (change : Change)

-- ready and sent distinguish the database commit from the external send.
-- Dispatch may overtake any other writer and may finish in any order.
inductive Reach (limit : Nat) : Db → Writer → List Ticket → List Ticket → Prop where
  | start : Reach limit {} .idle [] []
  | tick {db ready sent} (prev : Reach limit db .idle ready sent) (seconds : Nat) :
      Reach limit (DbStep db (.advance seconds)) .idle ready sent
  | lock {db ready sent} (prev : Reach limit db .idle ready sent) :
      Reach limit db (.locked db) ready sent
  | stageWrite {db snap ready sent c} (prev : Reach limit db (.locked snap) ready sent)
      (prepared : Prepared limit snap c) :
      Reach limit db (.staged snap c) ready sent
  | abort {db phase ready sent} (prev : Reach limit db phase ready sent) :
      Reach limit db .idle ready sent
  | commit {db snap ready sent c} (prev : Reach limit db (.staged snap c) ready sent) :
      Reach limit (c.apply snap) .idle (c.publish snap ++ ready) sent
  | send {db phase left right sent a}
      (prev : Reach limit db phase (left ++ a :: right) sent) :
      Reach limit db phase (left ++ right) (a :: sent)

-- A separate sequential specification has no writers, retries or send order.
inductive Serial (limit : Nat) : Db → List Ticket → Prop where
  | start : Serial limit {} []
  | tick {db log} (prev : Serial limit db log) (seconds : Nat) :
      Serial limit (DbStep db (.advance seconds)) log
  | write {db log c} (prev : Serial limit db log) (ok : Prepared limit db c) :
      Serial limit (c.apply db) (c.publish db ++ log)

def Consistent (limit : Nat) (db : Db) : Writer → Prop
  | .idle => True
  | .locked snap => snap = db
  | .staged snap c => snap = db ∧ Prepared limit db c

variable {limit : Nat} {db : Db} {phase : Writer} {ready sent : List Ticket}

theorem serializable (trace : Reach limit db phase ready sent) :
    Consistent limit db phase ∧
    ∃ log, Serial limit db log ∧ log.Perm (ready ++ sent) := by
  induction trace with
  | start => exact ⟨trivial,[],.start,.nil⟩
  | tick _ n ih =>
    obtain ⟨_,log,ok,perm⟩ := ih
    exact ⟨trivial,log,.tick ok n,perm⟩
  | lock _ ih => exact ⟨rfl,ih.2⟩
  | stageWrite _ prepared ih =>
    have eq := ih.1
    unfold Consistent at eq
    exact ⟨⟨eq,eq ▸ prepared⟩,ih.2⟩
  | abort _ ih => exact ⟨trivial,ih.2⟩
  | @commit db snap ready sent c _ ih =>
    obtain ⟨⟨rfl,prepared⟩,log,ok,perm⟩ := ih
    refine ⟨trivial,_,.write ok prepared,?_⟩
    rw [List.append_assoc]
    exact List.Perm.append_left _ perm
  | @send db phase left right sent a _ ih =>
    obtain ⟨safe,log,ok,perm⟩ := ih
    refine ⟨safe,log,ok,perm.trans ?_⟩
    rw [List.append_assoc, List.append_assoc, List.cons_append]
    exact List.Perm.append_left _ List.perm_middle.symm


private theorem serialSafe {log : List Ticket} (pos : 0 < limit)
    (serial : Serial limit db log) : ∀ a ∈ log, Ticket.authorized a limit := by
  induction serial with
  | start => simp
  | tick _ _ ih => exact ih
  | @write db log c _ ok ih =>
    cases c with
    | account => exact ih
    | claim r w =>
      intro a h
      rcases List.mem_cons.mp h with rfl | old
      · exact (claimSafe pos ok).1
      · exact ih a old

theorem dispatchSafe (trace : Reach limit db phase ready sent) (pos : 0 < limit)
    {a : Ticket} (dispatched : a ∈ sent) : Ticket.authorized a limit := by
  obtain ⟨log,serial,perm⟩ := (serializable trace).2
  exact serialSafe pos serial a (perm.mem_iff.mpr (List.mem_append_right _ dispatched))

def belongs (u day : Nat) (a : Ticket) : Bool :=
  decide (a.owner = u ∧ a.before.today = day)

-- Count by reservation day, even when HTTP dispatch crosses midnight.
-- Exact agreement with the counter is needed only until that day ends.
def Balanced (limit : Nat) (db : Db) (log : List Ticket) : Prop :=
  ∀ u day, log.countP (belongs u day) ≤ limit ∧
    (db.today ≤ day → log.countP (belongs u day) = Quota.usage day (db.counts u)) ∧
    (db.today < day → log.countP (belongs u day) = 0)

private theorem laterDay {log : List Ticket} {e : Event} (b : Balanced limit db log) :
    Balanced limit (DbStep db e) log := by
  have mono : db.today ≤ (DbStep db e).today := by
    apply Nat.div_le_div_right
    cases e with
    | advance n => exact Nat.le_add_right _ n
    | logout => exact Nat.le_refl _
    | issue r => simp only [DbStep, runTrace, Store.next]; split <;> exact Nat.le_refl _
  exact fun u d => ⟨(b u d).1, fun ge => (b u d).2.1 (Nat.le_trans mono ge),
    fun gt => (b u d).2.2 (Nat.lt_of_le_of_lt mono gt)⟩

private theorem payment {log : List Ticket} {r : Request} {w : Update} (pos : 0 < limit)
    (b : Balanced limit db log) (ok : Prepared limit db (.claim r w)) :
    Balanced limit (db.write w) (⟨r,db,w.owner⟩ :: log) := by
  obtain ⟨safe,value⟩ := claimSafe pos ok
  intro u d
  rw [List.countP_cons]
  by_cases owner : w.owner = u
  · subst u
    by_cases today : db.today = d
    · subst d
      have room := safe.2.2.2.1
      have old := (b w.owner db.today).2.1 (Nat.le_refl _)
      simp [-List.countP_eq_zero, belongs, old, Db.write, value, Quota.usage] at room ⊢
      exact ⟨room,Nat.le_refl _⟩
    · have future (ge : db.today ≤ d) :=
        (b w.owner d).2.2 (Nat.lt_of_le_of_ne ge today)
      have ne : (db.today : Int) ≠ (d : Int) := fun eq => today (Int.ofNat_inj.mp eq)
      refine ⟨by simpa [-List.countP_eq_zero, belongs, today] using (b w.owner d).1, ?_, ?_⟩
      · intro ge
        simp [-List.countP_eq_zero, belongs, today, Db.write, value, Quota.usage, ne, future ge]
      · intro gt
        simpa [-List.countP_eq_zero, belongs, today] using (b w.owner d).2.2 gt
  · simpa [-List.countP_eq_zero, belongs, owner, Ne.symm owner, Db.write, Db.today] using b u d

private theorem conserved {log : List Ticket} (pos : 0 < limit)
    (serial : Serial limit db log) : Balanced limit db log := by
  induction serial with
  | start =>
    intro u d
    have neg : (-1 : Int) ≠ d := Int.ne_of_lt (Int.lt_of_lt_of_le (by decide : (-1 : Int) < 0) (Int.natCast_nonneg d))
    simp [Quota.usage, neg]
  | tick _ _ ih => exact laterDay ih
  | @write db log c _ ok ih =>
    cases c with
    | account e =>
      have next := laterDay (e:=e) ih
      cases e <;> exact next
    | claim => exact payment pos ih ok

theorem concurrentBound (trace : Reach limit db phase ready sent) (pos : 0 < limit)
    (u d : Nat) :
    ready.countP (belongs u d) + sent.countP (belongs u d) ≤ limit := by
  obtain ⟨log,serial,perm⟩ := (serializable trace).2
  rw [← List.countP_append, ← perm.countP_eq]
  exact (conserved pos serial u d).1

theorem exactAccounting (trace : Reach limit db phase ready sent) (pos : 0 < limit)
    (u : Nat) :
    ready.countP (belongs u db.today) + sent.countP (belongs u db.today) =
      Quota.usage db.today (db.counts u) := by
  obtain ⟨log,serial,perm⟩ := (serializable trace).2
  rw [← List.countP_append, ← perm.countP_eq]
  exact (conserved pos serial u db.today).2.1 (Nat.le_refl _)

theorem rollbackSafe {snap : Db} {c : Change}
    (trace : Reach limit db (.staged snap c) ready sent) :
    snap = db ∧ Reach limit db .idle ready sent ∧
    ∃ log, Serial limit db log ∧ log.Perm (ready ++ sent) :=
  ⟨(serializable trace).1.1, .abort trace, (serializable trace).2⟩

-- A later writer can be mid-logout when a previously committed ticket
-- dispatches. The revoked cookie then has no way to reserve again.
theorem overlapWitness : ∃ (db : Db) (a : Ticket),
    Reach 1 db .idle [] [a] ∧ stage claimOps db 3 1 = none ∧
    lookup userOps db.history 3 = none := by
  let r : Request := ⟨"POST","/api/explain",3,true⟩
  let w : Update := ⟨1,0,1⟩
  have signup := (Reach.start (limit := 1)).lock.stageWrite
    (.register 1 2 3 true (by decide))
  have paid := signup.commit.lock.stageWrite (.claim r w (by decide) (by decide))
  have revoking := paid.commit.lock.stageWrite (.logout 3)
  have sent := Reach.send (left := []) (right := []) (a := ⟨r,_,1⟩) revoking
  exact ⟨_,_,sent.commit,by decide,by decide⟩

end AOD.Concurrent
