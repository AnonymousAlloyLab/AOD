import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

import org.json.JSONArray;
import org.json.JSONObject;
import edu.mit.csail.sdg.alloy4.A4Reporter;
import edu.mit.csail.sdg.ast.Command;
import edu.mit.csail.sdg.ast.Expr;
import edu.mit.csail.sdg.ast.ExprConstant;
import edu.mit.csail.sdg.translator.A4Options;
import edu.mit.csail.sdg.translator.A4Solution;
import edu.mit.csail.sdg.translator.TranslateAlloyToKodkod;
import kodkod.engine.satlab.SATFactory;

/** Replay a replacement in the actual student module, including its local helpers. */
public final class VerifyTargets {
    private static int time(JSONObject obj, int fallback) {
        int t = obj.has("time") ? obj.getInt("time") : fallback;
        if (t < 0) throw new IllegalArgumentException("Negative observation time");
        return t;
    }

    private static boolean differs(World w, A4Solution s, int t, JSONObject result) throws Exception {
        if (s.getBitwidth() != w.width || !Boolean.TRUE.equals(s.eval(w.facts, 0)))
            throw new IllegalStateException("Instance violates model facts or integer width");
        boolean student = (Boolean)s.eval(w.student, t);
        boolean reference = (Boolean)s.eval(w.oracle, t);
        if (student == reference) return false;
        result.put("status", "different").put("student", student)
              .put("reference", reference).put("time", t);
        return true;
    }

    private static A4Solution solve(World w, int t, String solver) throws Exception {
        Expr condition = Evaluate.at(w.student.iff(w.oracle).not(), t);
        if (solver.isEmpty()) return w.solve(condition);
        // Retry the same bounded command as World.solve with a different SAT backend.
        Expr goal = w.facts.and(condition);
        if (w.temporal) goal = goal.and(ExprConstant.TRUE.after());
        Command c = w.original;
        var run = new Command(c.pos, c.nameExpr, c.label, false, w.scope, w.width, c.maxseq,
            c.minprefix, c.maxprefix, c.expects, c.scope, c.additionalExactScopes,
            c.commandKeyword, goal, null);
        var opt = new A4Options();
        opt.noOverflow = false;
        opt.solver = SATFactory.get(solver);
        return TranslateAlloyToKodkod.execute_command(
            A4Reporter.NOP, w.module.getAllReachableSigs(), run, opt);
    }

    static JSONObject verify(String line) {
        JSONObject result = new JSONObject().put("checked", 0).put("solved", false);
        try {
            JSONObject request = new JSONObject(line);
            World w = new World(request);
            int t = time(request, 0);
            JSONArray examples = request.getJSONArray("examples");
            Concrete reader = new Concrete(w);
            for (int i = 0; i < examples.length(); i++) {
                result.put("index", i);
                JSONObject ex = examples.getJSONObject(i);
                A4Solution s = reader.read(ex.getJSONObject("instance"));
                boolean different = differs(w, s, time(ex, t), result);
                result.put("checked", i + 1);
                if (different) return result;
                result.remove("index");
            }
            if (request.optBoolean("solve", false)) {
                A4Solution s = solve(w, t, request.optString("solver", ""));
                if (s.satisfiable()) {
                    if (!differs(w, s, t, result))
                        throw new IllegalStateException("Solver witness failed concrete replay");
                    result.put("instance", w.snapshot(s));
                }
                result.put("solved", true);
            }
            if (!result.has("status")) result.put("status", "ok");
        } catch (Exception | AssertionError | StackOverflowError ex) {
            result.put("status", "error").put("error", ex.toString());
        }
        return result;
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line;
        while ((line = input.readLine()) != null) System.out.println(verify(line));
    }
}
