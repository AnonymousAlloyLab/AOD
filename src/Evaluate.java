import java.util.*;
import java.io.*;
import org.json.*;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.translator.*;

/** Typecheck candidate bodies and evaluate concrete examples in one module. */
public class Evaluate {
    final JSONObject req;
    final JSONArray bodies;
    final List<Integer> valid=new ArrayList<>();
    final List<Expr> options=new ArrayList<>();
    final World w;

    World withCandidates(List<Integer> indices) throws Exception {
        var source=new StringBuilder(req.getString("source"));
        for(int i:indices)
            source.append("\npred oddCandidate").append(i).append(" {\n").append(bodies.getString(i)).append("\n}\n");
        return new World(new JSONObject().put("source",source.toString()).put("predicate",req.getString("predicate"))
            .put("scope",req.getInt("scope")).put("bitwidth",req.getInt("bitwidth")));
    }
    // As in Experiment, a fast expression check only groups candidates. Any
    // uncertain body still gets a full predicate check before it can be dropped.
    boolean plausible(World base, int i) {
        try {
            if(base.expr("{\n"+bodies.getString(i)+"\n}").type().is_bool)return true;
        } catch(Exception ignored) {}
        try {withCandidates(List.of(i));return true;}
        catch(Exception invalid) {return false;}
    }
    // Retain a successful module so that a clean menu is parsed just once.
    World typecheck(List<Integer> ids, boolean probe) throws Exception {
        try {
            World checked=withCandidates(ids);
            valid.addAll(ids);
            return checked;
        } catch(Exception e) {
            if(ids.isEmpty())throw e;
            if(ids.size()==1)return null;
        }
        if(probe) {
            World base=new World(req);
            var group=new ArrayList<Integer>();
            for(int i:ids)if(plausible(base,i))group.add(i);
            if(group.isEmpty())return base;
            if(group.size()<ids.size())return typecheck(group,false);
        }
        // Split any remaining failures and recombine survivors in menu order.
        int mid=ids.size()/2;
        typecheck(ids.subList(0,mid),false);
        typecheck(ids.subList(mid,ids.size()),false);
        return null;
    }
    Evaluate(JSONObject req)throws Exception {
        this.req=req;
        bodies=req.optJSONArray("bodies",new JSONArray());
        List<Integer> ids=new ArrayList<>();
        for(int i=0;i<bodies.length();i++)ids.add(i);
        // Only rebuild a combined module if the menu had to be split.
        World checked=typecheck(ids,true);
        w=checked!=null ? checked : withCandidates(valid);
        if(valid.isEmpty())return;
        // Resolve each generated predicate from the checked module once, as in
        // Experiment, instead of parsing one extra expression per candidate.
        var functions=new HashMap<String,Func>();
        for(Func f:w.module.getAllFunc())functions.put(f.label,f);
        for(var it=valid.iterator();it.hasNext();) {
            Func f=Objects.requireNonNull(functions.get("this/oddCandidate"+it.next()));
            if(!w.temporal && f.getBody().hasTemporal()) it.remove();
            else options.add(f.call());
        }
    }
    JSONObject votes(A4Solution s,int time)throws Exception{
        if (!Boolean.TRUE.equals(s.eval(w.facts,0)))
            return new JSONObject().put("error","The instance violates a model fact. Check the Layout constraints in the source.");
        JSONObject value=new JSONObject().put("student",s.eval(w.student,time)).put("reference",s.eval(w.oracle,time));
        StringBuilder bits=new StringBuilder();
        for(Expr c:options){
            try {bits.append(Boolean.TRUE.equals(s.eval(c,time))?'1':'0');}
            catch(Exception e){bits.append('?');}
        }
        return value.put("bits",bits.toString());
    }
    static Expr at(Expr formula,int time){
        for(int i=0;i<time;i++)formula=formula.after();
        return formula;
    }
    // First look for a split without consulting the oracle. Only after an UNSAT
    // result, check the common behavior against the exercise separately.
    JSONObject check(int time)throws Exception {
        if(options.isEmpty() || options.size()!=bodies.length())throw new IllegalStateException("Invalid candidate set");
        Expr base=options.get(0);
        if(options.size()>1){
            Expr diff=ExprConstant.FALSE;
            for(int i=1;i<options.size();i++)diff=diff.or(base.iff(options.get(i)).not());
            var s=w.solve(at(diff,time));
            if(s.satisfiable()){
                JSONObject values=votes(s,time);
                String bits=values.getString("bits");
                if(!bits.contains("1") || !bits.contains("0") || bits.contains("?"))
                    throw new IllegalStateException("Unconfirmed distinguishing witness");
                return new JSONObject().put("result","split").put("instance",w.snapshot(s)).put("bits",bits);
            }
        }
        var counter=w.solve(at(base.iff(w.oracle).not(),time));
        if(!counter.satisfiable())return new JSONObject().put("result","equivalent");
        JSONObject value=votes(counter,time);
        if((value.getString("bits").charAt(0)=='1')==value.getBoolean("reference"))
            throw new IllegalStateException("Unconfirmed disagreement with the reference");
        return new JSONObject().put("result","different").put("instance",w.snapshot(counter))
            .put("reference",value.getBoolean("reference"));
    }
    JSONObject evaluate()throws Exception{
        if(req.optBoolean("check"))return check(req.getInt("time"));
        var reader=new Concrete(w);
        JSONArray results=new JSONArray();
        for(Object o:req.getJSONArray("examples")){
            var ex=(JSONObject)o;
            results.put(votes(reader.read(ex.getJSONObject("instance")),ex.optInt("time",0)));
        }
        return new JSONObject().put("results",results).put("use",valid);
    }
    public static void main(String[] args)throws Exception {
        BufferedReader input=new BufferedReader(new InputStreamReader(System.in));
        String line;
        while((line=input.readLine())!=null){
            try {System.out.println(new Evaluate(new JSONObject(line)).evaluate());}
            catch(Throwable ex){ex.printStackTrace(System.err);System.out.println(new JSONObject().put("error",ex.toString()));}
        }
    }
}
