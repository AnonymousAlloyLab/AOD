import java.io.*;
import java.util.*;
import org.json.*;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.translator.*;

/** Experiment protocol with a concrete evaluator for large static univ products.
 * Alloy still parses, typechecks, evaluates the atomic formulas and oracle, and
 * solves the unmodified bounded disagreement and equivalence queries.
 */
public final class StudioUniv {
    final Experiment task;
    final Map<Integer,Expr> guards = new HashMap<>();

    StudioUniv(JSONObject req) throws Exception {
        task = new Experiment(req);
        if (task.w.temporal || task.time != 0) throw new IllegalArgumentException("Expected static model");
        for (int i=0; i<task.options.size(); ++i) {
            Expr body = ((ExprCall)task.options.get(i).deNOP()).fun.getBody().deNOP();
            if (task.bodies.getString(task.use.get(i)).contains("univ")) guards.put(i,body);
        }
    }

    // Three-valued partial evaluation. Zero denotes dependence on unassigned
    // variables. A nonzero result holds for every extension of this prefix.
    static final int YES=1, NO=-1, WAIT=0;
    interface Formula { int value(int bound); }

    static final class Instance {
        final A4Solution solution;
        final Map<String,Integer> atoms = new HashMap<>();
        final int size;
        final List<ExprVar> variables = new ArrayList<>();
        int[] assignment = new int[0];

        Instance(A4Solution s) {
            solution=s;
            for (A4Tuple t:s.eval(Sig.UNIV,0)) atoms.put(t.atom(0),atoms.size());
            size=atoms.size();
        }

        /** A leaf such as u->f in follows contributes a two-dimensional truth
         * table even inside a five-variable quantifier. Use Alloy itself to
         * compute it, including integer atoms, ordering atoms and restrictions.
         */
        Formula leaf(Expr e) throws Exception {
            var decls = new ArrayList<Decl>();
            int[] slots = new int[variables.size()];
            for(int i=0;i<variables.size();++i) {
                ExprVar v = variables.get(i);
                if (!e.hasVar(v)) continue;
                slots[decls.size()]=i;
                decls.add(new Decl(null,null,null,null,List.of(v),Sig.UNIV.oneOf()));
            }
            int width=decls.size();
            if (width==0) {
                boolean answer=(Boolean)solution.eval(e,0);
                return bound -> answer?YES:NO;
            }
            Expr table=ExprQt.Op.COMPREHENSION.make(e.pos,e.closingBracket,decls,e);
            A4TupleSet tuples=(A4TupleSet)solution.eval(table,0);
            int capacity=1;
            for(int j=0;j<width;j++)capacity=Math.multiplyExact(capacity,size);
            BitSet values=new BitSet();
            for(A4Tuple tuple:tuples) {
                int key=0;
                for(int j=0;j<width;j++) key=key*size+atoms.get(tuple.atom(j));
                values.set(key);
            }
            int required=slots[width-1]+1;
            return bound -> {
                if(bound<required)return WAIT;
                int key=0;
                for(int j=0;j<width;j++)key=key*size+assignment[slots[j]];
                return values.get(key)?YES:NO;
            };
        }

        Formula formula(Expr input) throws Exception {
            Expr e=input.deNOP();
            if (e instanceof ExprQt q) return quantified(q);
            if (e instanceof ExprUnary u && u.op==ExprUnary.Op.NOT) {
                Formula p=formula(u.sub);
                return n -> -p.value(n);
            }
            if (e instanceof ExprList list && (list.op==ExprList.Op.AND || list.op==ExprList.Op.OR)) {
                Formula[] parts=new Formula[list.args.size()];
                for(int j=0;j<parts.length;j++)parts[j]=formula(list.args.get(j));
                int decisive=list.op==ExprList.Op.AND?NO:YES;
                return n -> {
                    int result=-decisive;
                    for(Formula p:parts) {
                        int t=p.value(n);
                        if(t==decisive)return t;
                        if(t==WAIT)result=WAIT;
                    }
                    return result;
                };
            }
            if (e instanceof ExprBinary b) {
                switch (b.op) {
                    case AND, OR, IMPLIES, IFF -> {
                        Formula x=formula(b.left), y=formula(b.right);
                        return switch (b.op) {
                            case AND -> n -> Math.min(x.value(n),y.value(n));
                            case OR -> n -> Math.max(x.value(n),y.value(n));
                            case IMPLIES -> n -> Math.max(-x.value(n),y.value(n));
                            case IFF -> n -> x.value(n)*y.value(n);
                            default -> throw new AssertionError();
                        };
                    }
                }
            }
            return leaf(e);
        }

        /** Closed unary domains, singleton aliases and optional disjoint groups. Count up to
         * two satisfying assignments for ONE/LONE, one for SOME/NO, or one
         * falsifying assignment for ALL. Never prune by a guessed type guard.
         */
        Formula quantified(ExprQt q) throws Exception {
            int first=variables.size(), end=first+q.count();
            int[][] domains=new int[end][];
            int[] from=new int[end], completions=new int[end+1];
            int[] singleton = new int[end];
            Arrays.fill(singleton,-1);
            for(Decl decl:q.decls) {
                Expr domain=decl.expr.deNOP();
                if(!(domain instanceof ExprUnary u) || u.op!=ExprUnary.Op.ONEOF)
                    throw new IllegalArgumentException("Expected singleton declarations "+q);
                domain=u.sub.deNOP();
                int alias=variables.indexOf(domain);
                for(ExprVar v:variables) if(alias<0 && domain.hasVar(v))
                    throw new IllegalArgumentException("Dependent domain "+q);
                if(domain.type().arity()!=1 || decl.disjoint2!=null)
                    throw new IllegalArgumentException("Unsupported domain "+q);
                int[] options=new int[1];
                if(alias<0) {
                    A4TupleSet set=(A4TupleSet)solution.eval(domain,0);
                    options=new int[set.size()];
                    int k=0;
                    for(A4Tuple t:set)options[k++]=atoms.get(t.atom(0));
                }
                int start=variables.size();
                for(ExprHasName v:decl.names) {
                    int i=variables.size();
                    singleton[i]=alias;
                    domains[i]=options;
                    from[i]=decl.disjoint==null?i:start;
                    variables.add((ExprVar)v);
                }
            }
            if(assignment.length<end)assignment=new int[end];
            Formula body=formula(q.sub);
            variables.subList(first,end).clear();
            completions[end]=1;
            for(int i=end-1;i>=first;--i)
                completions[i]=Math.min(2,completions[i+1]*Math.max(0,domains[i].length-(i-from[i])));
            int desired=q.op==ExprQt.Op.ALL?NO:YES;
            int limit=q.op==ExprQt.Op.ONE || q.op==ExprQt.Op.LONE?2:1;
            return new Formula() {
                int count(int i) {
                    if(completions[i]==0)return 0;
                    int value=body.value(i);
                    if(value!=WAIT)return value==desired?completions[i]:0;
                    if(i==end)throw new IllegalStateException("Unbound variable in "+q);
                    if(singleton[i]>=0) {
                        assignment[i]=assignment[singleton[i]];
                        return count(i+1);
                    }
                    int total=0;
                    next: for(int a:domains[i]) {
                        for(int j=from[i];j<i;j++)if(assignment[j]==a)continue next;
                        assignment[i]=a;
                        total+=count(i+1);
                        if(total>=limit)break;
                    }
                    return total;
                }
                public int value(int bound) {
                    if(bound<first)return WAIT;
                    int total=count(first);
                    boolean holds=switch(q.op) {
                        case ALL, NO -> total==0;
                        case SOME -> total>0;
                        case ONE -> total==1;
                        case LONE -> total<=1;
                        default -> throw new IllegalArgumentException("Unsupported quantifier "+q);
                    };
                    return holds?YES:NO;
                }
            };
        }

        boolean eval(Expr e) throws Exception {
            int result=formula(e).value(0);
            if(result==WAIT)throw new IllegalStateException("Unbound guard "+e);
            return result==YES;
        }
    }

    JSONObject vote(A4Solution s, List<Integer> pool) throws Exception {
        var instance = new Instance(s);
        var original = new ArrayList<>(task.options);
        try {
            for(int i:pool) if(guards.containsKey(i)) {
                boolean truth=instance.eval(guards.get(i));
                task.options.set(i,truth?ExprConstant.TRUE:ExprConstant.FALSE);
            }
            // Delegate all other concrete evaluations, facts and oracle to Experiment.
            return task.vote(s,pool,null);
        } finally {
            task.options.clear();
            task.options.addAll(original);
        }
    }

    JSONObject run() throws Exception {
        var pool=new ArrayList<Integer>();
        for(int i=0;i<task.options.size();++i)pool.add(i);
        JSONArray results=new JSONArray();
        for(Object x:task.req.getJSONArray("examples")){
            results.put(vote(task.reader.read((JSONObject)x),pool));
            if(results.length()==2){
                var keep=new ArrayList<Integer>();
                for(int i:pool){
                    boolean fits=true;
                    for(int j=0;j<2;j++){
                        var r=results.getJSONObject(j);
                        fits &= r.getString("bits").charAt(i)==(r.getBoolean("reference")?'1':'0');
                    }
                    if(fits)keep.add(i);
                }
                pool=keep;
            }
        }
        return new JSONObject().put("use",task.use).put("kept",pool).put("results",results);
    }

    JSONObject witness(A4Solution s,List<Integer> pool,boolean split) throws Exception {
        JSONObject raw=vote(s,pool), instance=task.w.snapshot(s);
        JSONObject replay=vote(task.reader.read(instance),pool);
        String bits=raw.getString("bits");
        boolean answer=raw.getBoolean("reference");
        if(!bits.equals(replay.getString("bits")) || answer!=replay.getBoolean("reference")
           || bits.contains("?") || (split && (!bits.contains("0") || !bits.contains("1")))
           || (!split && (bits.charAt(0)=='1')==answer))
           throw new IllegalStateException("Solver snapshot failed replay");
        return new JSONObject().put("result",split?"split":"different").put("bits",bits)
            .put(split?"answer":"reference",answer).put("instance",instance);
    }

    JSONObject check(JSONArray ids) throws Exception {
        var pool=new ArrayList<Integer>();
        for(Object i:ids)pool.add(task.use.indexOf((Integer)i));
        if(Collections.disjoint(pool,guards.keySet()))return task.check(ids);
        // Static time zero. Use the unmodified predicates for both solver queries.
        Expr base=task.options.get(pool.get(0));
        if(pool.size()>1){
            Expr diff=ExprConstant.FALSE;
            for(int i=1;i<pool.size();i++)diff=diff.or(base.iff(task.options.get(pool.get(i))).not());
            var s=task.w.solve(diff);
            if(s.satisfiable())return witness(s,pool,true);
        }
        var counter=task.w.solve(base.iff(task.w.oracle).not());
        if(!counter.satisfiable())return new JSONObject().put("result","equivalent");
        return witness(counter,pool,false);
    }

    public static void main(String[] args)throws Exception {
        var input=new BufferedReader(new InputStreamReader(System.in));
        String line;
        StudioUniv runner=null;
        while((line=input.readLine())!=null) {
            var r=new JSONObject(line);
            if(r.has("bodies"))runner=new StudioUniv(r);
            System.out.println(r.has("active") ? runner.check(r.getJSONArray("active")) : runner.run());
        }
    }
}
