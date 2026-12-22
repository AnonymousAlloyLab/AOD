import java.io.*;
import java.util.*;
import org.json.*;
import edu.mit.csail.sdg.ast.Expr;

/** Batch witness builder. Never infer a label from the solver result. */
public class Seed {
    static JSONObject generate(JSONObject row) throws Exception {
        World w=new World(row);
        JSONObject out=new JSONObject().put("schema",w.schema());
        String mode=row.getString("mode");

        Expr test=switch(mode) {
            case "under" -> w.student.and(w.oracle.not());
            case "over" -> w.student.not().and(w.oracle);
            case "positive" -> w.oracle;
            case "negative" -> w.oracle.not();
            case "schema" -> null;
            default -> throw new IllegalArgumentException(mode);
        };
        if(test==null)return out;
        int time=row.optInt("time",0);
        Expr goal=test;
        for(int i=0;i<time;i++)goal=goal.after();
        var s=w.solve(goal);
        if(!s.satisfiable())return out.put("unsat",true);
        boolean student=(Boolean)s.eval(w.student,time), ref=(Boolean)s.eval(w.oracle,time);
        if(!Boolean.TRUE.equals(s.eval(test,time)) || s.getBitwidth()!=w.width)
            throw new IllegalStateException("Witness replay failed "+student+" "+ref+" "+s.isTemporal());
        return out.put("instance",w.snapshot(s)).put("student",student).put("reference",ref);
    }
    public static void main(String[] args) throws Exception {
        var reader=new BufferedReader(new InputStreamReader(System.in));
        String line;
        while((line=reader.readLine())!=null){
            try {System.out.println(generate(new JSONObject(line)));}
            catch(Throwable e){System.out.println(new JSONObject().put("error",e.toString()));}
        }
    }
}
