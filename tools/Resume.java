import java.util.*;
import java.io.*;
import org.json.*;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.alloy4.A4Reporter;
import edu.mit.csail.sdg.translator.*;
import kodkod.engine.satlab.SATFactory;

/** Continue a timed-out split or comparison without changing the Alloy bounds. */
public final class Resume {
    static A4Solution solve(World w, Expr condition, String backend) throws Exception {
        Expr goal=w.facts.and(condition);
        if (w.temporal) goal=goal.and(ExprConstant.TRUE.after());
        var c=w.original;
        var command=new Command(c.pos,c.nameExpr,c.label,false,w.scope,w.width,c.maxseq,
            c.minprefix,c.maxprefix,c.expects,c.scope,c.additionalExactScopes,c.commandKeyword,goal,null);
        var opt=new A4Options();
        opt.noOverflow=false;
        opt.solver=SATFactory.get(backend);
        return TranslateAlloyToKodkod.execute_command(A4Reporter.NOP,w.module.getAllReachableSigs(),command,opt);
    }

    static JSONObject check(JSONObject req) throws Exception {
        Experiment task=new Experiment(req);
        var pool=new ArrayList<Integer>();
        for (Object i:req.getJSONArray("active"))pool.add(task.use.indexOf((Integer)i));
        String backend=req.getString("backend");
        Expr base=task.options.get(pool.get(0));
        if(pool.size()>1){
            Expr diff=ExprConstant.FALSE;
            for(int i=1;i<pool.size();i++)
                diff=diff.or(base.iff(task.options.get(pool.get(i))).not());
            var s=solve(task.w,Evaluate.at(diff,task.time),backend);
            if(s.satisfiable())return task.witness(s,pool,true);
        }
        var s=solve(task.w,Evaluate.at(base.iff(task.w.oracle).not(),task.time),backend);
        if(!s.satisfiable())return new JSONObject().put("result","equivalent");
        return task.witness(s,pool,false);
    }
    public static void main(String[] args) throws Exception {
        System.out.println(check(new JSONObject(new BufferedReader(new InputStreamReader(System.in)).readLine())));
    }
}
