import java.io.*;
import java.util.*;
import org.json.*;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.translator.*;

/**
 * Evaluate static 4/5-variable univ guards from the Experiment menu.
 * All atoms, including integers and ordering atoms, come from Alloy's own
 * univ evaluation. Positions in the final variable's mask are all its
 * possible valuations. Earlier variables range independently over all atoms.
 * No membership constraint is used to narrow the quantifier.
 */
public final class UnivExperiment {
    final Experiment task;
    final Map<Integer,ExprQt> guards = new HashMap<>();

    UnivExperiment(JSONObject r) throws Exception {
        task = new Experiment(r);
        if (task.w.temporal || task.time != 0) throw new IllegalArgumentException("Expected static model");
        for (int i=0; i<task.options.size(); ++i) {
            Expr body = ((ExprCall)task.options.get(i).deNOP()).fun.getBody().deNOP();
            if (!(body instanceof ExprQt q)) continue;
            String text=task.bodies.getString(task.use.get(i));
            if (!text.contains("univ") || (q.count()<4 && text.indexOf("univ")==text.lastIndexOf("univ"))) continue;
            guards.put(i,q);
        }
        if (guards.isEmpty()) throw new IllegalArgumentException("No supported guards in this menu");
    }

    interface Mask { long get(); }

    static final class Instance {
        final A4Solution s;
        final Map<String,Integer> index = new HashMap<>();
        final int n;
        final long full;
        int last;
        final int[] values = new int[5];
        final Map<Expr,Integer> slots = new IdentityHashMap<>();

        Instance(A4Solution s) {
            this.s=s;
            for (A4Tuple t:s.eval(Sig.UNIV,0)) index.put(t.atom(0),index.size());
            n=index.size();
            if (n==0 || n>=64) throw new IllegalArgumentException("Unexpected universe size "+n);
            full=(1L<<n)-1L;
        }

        int slot(Expr x) {
            return Objects.requireNonNull(slots.get(x.deNOP()),"Unbound variable "+x);
        }

        Mask equal(int a, int b) {
            if (a==b) return ()->full;
            if (a==last) return ()->1L<<values[b];
            if (b==last) return ()->1L<<values[a];
            return ()->values[a]==values[b]?full:0L;
        }

        Mask membership(ExprBinary predicate) throws Exception {
            Expr left=predicate.left.deNOP(), right=predicate.right.deNOP();
            boolean eq=predicate.op==ExprBinary.Op.EQUALS || predicate.op==ExprBinary.Op.NOT_EQUALS;
            if (right instanceof ExprVar) return equal(slot(left),slot(right));
            if (!(right instanceof Sig || right instanceof Sig.Field ||
                  (right instanceof ExprBinary b && b.op==ExprBinary.Op.DOMAIN &&
                   b.left.deNOP() instanceof Sig && b.right.deNOP() instanceof Sig.Field)))
                throw new IllegalArgumentException("Expected closed relation "+right);
            A4TupleSet relation=(A4TupleSet)s.eval(right,0);
            if (eq && relation.size()!=1) return ()->0L;
            if (left instanceof ExprVar) {
                int a=slot(left);
                long m=0L;
                for(A4Tuple t:relation) m |= 1L<<index.get(t.atom(0));
                final long members=m;
                return a==last ? ()->members : ()->(members&(1L<<values[a]))!=0?full:0L;
            }
            if (!(left instanceof ExprBinary pair) || pair.op!=ExprBinary.Op.ARROW)
                throw new IllegalArgumentException("Expected tuple "+left);
            int a=slot(pair.left), b=slot(pair.right);
            if (a==b) throw new IllegalArgumentException("Unexpected repeated variable "+left);
            long[] rows=new long[n], cols=new long[n];
            for(A4Tuple t:relation) {
                int i=index.get(t.atom(0)), j=index.get(t.atom(1));
                rows[i]|=1L<<j;
                cols[j]|=1L<<i;
            }
            if (a==last) return ()->cols[values[b]];
            if (b==last) return ()->rows[values[a]];
            return ()->(rows[values[a]] & (1L<<values[b]))!=0?full:0L;
        }

        Mask formula(Expr input) throws Exception {
            Expr x=input.deNOP();
            if (x instanceof ExprQt nested) {
                int start=slots.size();
                bind(nested);
                Mask inside=formula(nested.sub);
                int end=start+nested.count();
                if(nested.op==ExprQt.Op.SOME)return ()->reduce(inside,start,end,false);
                if(nested.op==ExprQt.Op.NO)return ()->full^reduce(inside,start,end,false);
                if(nested.op==ExprQt.Op.ALL)return ()->reduce(inside,start,end,true);
                throw new IllegalArgumentException("Unsupported nested quantifier "+nested);
            }
            if (x instanceof ExprList list) {
                Mask[] parts=new Mask[list.args.size()];
                for(int i=0;i<parts.length;++i) parts[i]=formula(list.args.get(i));
                if(list.op==ExprList.Op.AND) return ()->{
                    long result=full;
                    for (Mask p:parts) if ((result &= p.get())==0) break;
                    return result;
                };
                if(list.op==ExprList.Op.OR) return ()->{
                    long result=0L;
                    for (Mask p:parts) if ((result |= p.get())==full) break;
                    return result;
                };
            }
            if (x instanceof ExprUnary u && u.op==ExprUnary.Op.NOT) {
                Mask p=formula(u.sub);
                return ()->full ^ p.get();
            }
            if (x instanceof ExprBinary b) {
                if (b.op==ExprBinary.Op.IN || b.op==ExprBinary.Op.EQUALS) return membership(b);
                if (b.op==ExprBinary.Op.NOT_IN || b.op==ExprBinary.Op.NOT_EQUALS) {
                    Mask p=membership(b);
                    return ()->full ^ p.get();
                }
                Mask a=formula(b.left), z=formula(b.right);
                if (b.op==ExprBinary.Op.IMPLIES) return ()->(full ^ a.get()) | z.get();
                if (b.op==ExprBinary.Op.AND) return ()->a.get() & z.get();
                if (b.op==ExprBinary.Op.OR) return ()->a.get() | z.get();
            }
            throw new IllegalArgumentException("Unsupported guard "+x);
        }

        void bind(ExprQt q){
            for (Decl d: q.decls) {
                Expr x = d.expr.deNOP();
                if (x instanceof ExprUnary u && u.op == ExprUnary.Op.ONEOF) x=u.sub.deNOP();
                if (d.disjoint!=null || d.disjoint2!=null || x!=Sig.UNIV)
                    throw new IllegalArgumentException("Expected independent univ declarations: "+q);
            }
            for(int i=0;i<q.count();i++)slots.put(q.get(i),slots.size());
        }

        // Inner quantifiers fold their own assignments pointwise, preserving
        // every bit of the outer quantifier's final variable.
        long reduce(Mask body, int i, int end, boolean all) {
            if(i==end)return body.get();
            long result=all?full:0L;
            for(values[i]=0;values[i]<n;values[i]++) {
                long v=reduce(body,i+1,end,all);
                if(all) {result &= v; if(result==0)break;}
                else {result |= v; if(result==full)break;}
            }
            return result;
        }

        boolean any(Mask body, int i, long flip) {
            if (i==last) return (body.get() ^ flip)!=0;
            for (values[i]=0;values[i]<n;values[i]++) if (any(body,i+1,flip)) return true;
            return false;
        }

        boolean eval(ExprQt q) throws Exception {
            slots.clear();
            last=q.count()-1;
            bind(q);
            Mask body=formula(q.sub);
            return switch(q.op) {
                case ALL -> !any(body,0,full);
                case SOME -> any(body,0,0L);
                case NO -> !any(body,0,0L);
                default -> throw new IllegalArgumentException("Unsupported quantifier "+q.op);
            };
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
        System.err.println("Fast guards "+guards.size()+" of "+task.use.size()+"; pair survivors "+pool.size()+
            ", including guards "+pool.stream().filter(guards::containsKey).map(i->task.use.get(i)).toList());
        return new JSONObject().put("use",task.use).put("kept",pool).put("results",results);
    }

    JSONObject witness(A4Solution s,List<Integer> pool,boolean split) throws Exception {
        System.err.println("Replaying SAT witness");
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
        // Exactly Experiment.check( ) using the unmodified quantified predicates.
        Expr base=task.options.get(pool.get(0));
        if(pool.size()>1){
            Expr diff=ExprConstant.FALSE;
            for(int i=1;i<pool.size();i++)diff=diff.or(base.iff(task.options.get(pool.get(i))).not());
            System.err.println("Solving full disagreement query");
            var s=task.w.solve(diff);
            if(s.satisfiable())return witness(s,pool,true);
        }
        System.err.println("Solving full reference query");
        var counter=task.w.solve(base.iff(task.w.oracle).not());
        if(!counter.satisfiable())return new JSONObject().put("result","equivalent");
        return witness(counter,pool,false);
    }

    public static void main(String[] args)throws Exception {
        var input=new BufferedReader(new InputStreamReader(System.in));
        String line;
        UnivExperiment runner=null;
        while((line=input.readLine())!=null) {
            var r=new JSONObject(line);
            if(r.has("bodies"))runner=new UnivExperiment(r);
            System.out.println(r.has("active") ? runner.check(r.getJSONArray("active")) : runner.run());
        }
    }
}
