import java.io.*;
import java.util.*;
import org.json.*;
import edu.mit.csail.sdg.alloy4.A4Reporter;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.parser.CompUtil;
import edu.mit.csail.sdg.translator.A4Solution;

/** Batch evaluator for the oracle experiment. Uses the same declarations and
 * Alloy solver queries as Evaluate, with one final compiled module per menu. */
public final class Experiment {
    final JSONObject req;
    final JSONArray bodies;
    final List<Integer> use = new ArrayList<>();
    final List<Expr> options = new ArrayList<>();
    final World w;
    final Concrete reader;
    final int time;
    static final String path = new File(System.getProperty("java.io.tmpdir"),"menu.als").getAbsolutePath();

    String source(List<Integer> ids) {
        var text = new StringBuilder(req.getString("source"));
        for (int id: ids) text.append("\npred oddCandidate").append(id)
            .append(" {\n").append(bodies.getString(id)).append("\n}\n");
        return text.toString();
    }

    // A fast expression check only partitions the work. Even a rejected
    // expression is re-tested as a complete predicate before it is discarded.
    boolean valid(List<Integer> ids) {
        try {
            var files = new HashMap<String, String>();
            files.put(path, source(ids));
            CompUtil.parseEverything_fromFile(A4Reporter.NOP,files,path);
            return true;
        } catch (edu.mit.csail.sdg.alloy4.Err e) {return false;}
    }

    void split(List<Integer> ids) {
        if (ids.isEmpty()) return;
        if (valid(ids)) use.addAll(ids);
        else if (ids.size()>1) {
            int k=ids.size()/2;
            split(ids.subList(0,k));
            split(ids.subList(k,ids.size()));
        }
    }

    Experiment(JSONObject r) throws Exception {
        req=r;
        time=r.optInt("time",0);
        bodies=r.getJSONArray("bodies");
        var maybe = new ArrayList<Integer>();
        World base = new World(req);
        for (int i=0;i<bodies.length();i++){
            boolean ok;
            try { ok=base.expr("{\n"+bodies.getString(i)+"\n}").type().is_bool; }
            catch (Exception e) { ok=false; }
            if (ok) maybe.add(i);
            else if (valid(List.of(i))) use.add(i);
        }
        split(maybe);
        Collections.sort(use);
        w=new World(new JSONObject().put("source",source(use)).put("predicate",r.getString("predicate"))
            .put("scope",r.getInt("scope")).put("bitwidth",r.getInt("bitwidth")));
        var functions = new HashMap<String,Func>();
        for (Func f: w.module.getAllFunc()) functions.put(f.label,f);
        for(var it=use.iterator();it.hasNext();) {
            Func f=Objects.requireNonNull(functions.get("this/oddCandidate"+it.next()));
            if (!w.temporal && f.getBody().hasTemporal()) it.remove();
            else options.add(f.call());
        }
        reader = new Concrete(w);
    }

    // Reuse concrete evaluations only for self-contained shared bodies. A
    // change of fixed model text, observation, bounds or temporal mode flushes the cache.
    static String environment;
    static final Map<String,Map<String,Character>> cache = new LinkedHashMap<>() {
        protected boolean removeEldestEntry(Map.Entry<String,Map<String,Character>> e) {return size()>600;}
    };
    JSONObject vote(A4Solution s,List<Integer> pool,JSONObject instance) throws Exception {
        if (!Boolean.TRUE.equals(s.eval(w.facts,0))) return new JSONObject().put("error","facts");
        var memo = instance == null || environment == null ? null :
            cache.computeIfAbsent(instance.toString(), x -> new HashMap<>());
        StringBuilder bits=new StringBuilder();
        for(int i:pool) {
            String body=bodies.getString(use.get(i));
            boolean shared=memo!=null && !body.contains("inv") && memo.size()<500;
            Character value=shared?memo.get(body):null;
            if (value==null) {
                try {value=Boolean.TRUE.equals(s.eval(options.get(i),time))?'1':'0';}
                catch(Exception e){value='?';}
                if (shared && value!='?')memo.put(body,value);
            }
            bits.append(value);
        }
        return new JSONObject().put("reference",s.eval(w.oracle,time)).put("bits",bits.toString());
    }
    JSONObject run() throws Exception {
        String env=req.has("environment")?req.getString("environment")+":"+w.temporal:null;
        if(!Objects.equals(environment,env))cache.clear();
        environment=env;
        var pool = new ArrayList<Integer>();
        for (int i=0;i<options.size();i++)pool.add(i);
        var results=new JSONArray();
        for(Object o:req.getJSONArray("examples")){
            var x=(JSONObject)o;
            var value=vote(reader.read(x), pool, x);
            results.put(value);
            if(results.length()==2) {
                ArrayList<Integer> keep=new ArrayList<>();
                for(int i:pool) {
                    boolean fits=true;
                    for(int j=0;j<2;j++){
                        JSONObject v=results.getJSONObject(j);
                        fits &= v.getString("bits").charAt(i)==(v.getBoolean("reference")?'1':'0');
                    }
                    if(fits)keep.add(i);
                }
                pool=keep;
            }
        }
        return new JSONObject().put("results",results).put("use",use).put("kept",pool);
    }

    JSONObject witness(A4Solution s,List<Integer> pool,boolean split) throws Exception {
        JSONObject raw=vote(s,pool,null);
        JSONObject instance=w.snapshot(s);
        JSONObject replay=vote(reader.read(instance),pool,null);
        String bits=raw.getString("bits");
        boolean answer=raw.getBoolean("reference");
        if(!bits.equals(replay.getString("bits")) || answer!=replay.getBoolean("reference")
            || bits.contains("?") || (split && (!bits.contains("0") || !bits.contains("1")))
            || (!split && (bits.charAt(0)=='1')==answer))
            throw new IllegalStateException("Solver snapshot failed concrete replay");
        return new JSONObject().put("result",split?"split":"different").put("bits",bits)
            .put(split?"answer":"reference",answer).put("instance",instance);
    }

    JSONObject check(JSONArray indices)throws Exception {
        var pool=new ArrayList<Integer>();
        for(Object i:indices)pool.add(use.indexOf((Integer)i));
        Expr base=options.get(pool.get(0));
        if(pool.size()>1){
            Expr diff=ExprConstant.FALSE;
            for(int i=1;i<pool.size();i++)diff=diff.or(base.iff(options.get(pool.get(i))).not());
            var s=w.solve(Evaluate.at(diff,time));
            if(s.satisfiable())return witness(s,pool,true);
        }
        var counter=w.solve(Evaluate.at(base.iff(w.oracle).not(),time));
        if(!counter.satisfiable())return new JSONObject().put("result","equivalent");
        return witness(counter,pool,false);
    }

    public static void main(String[] args)throws Exception {
        BufferedReader input=new BufferedReader(new InputStreamReader(System.in));
        String line;
        Experiment task=null;
        while((line=input.readLine())!=null){
            try {
                JSONObject req=new JSONObject(line);
                if(req.has("bodies"))task=new Experiment(req);
                System.out.println(req.has("active")?task.check(req.getJSONArray("active")):task.run());
            }catch(Throwable ex){ex.printStackTrace(System.err);System.out.println(new JSONObject().put("error",ex.toString()));}
        }
    }
}
