import java.util.*;
import org.json.*;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.parser.*;
import edu.mit.csail.sdg.translator.*;
import edu.mit.csail.sdg.alloy4.A4Reporter;
import edu.mit.csail.sdg.alloy4.Util;

/** One source file in the v3.8 catalog, retaining its facts, helpers and libraries. */
class World {
    final CompModule module;
    final Expr student, oracle, facts;
    final Command original;
    final int scope, width;
    final boolean temporal;
    final LinkedHashMap<String,Sig> sigs = new LinkedHashMap<>();
    final LinkedHashMap<String,Sig.Field> fields = new LinkedHashMap<>();
    final String ordered;
    final Expr first, next;

    World(JSONObject row) throws Exception {
        scope = row.getInt("scope"); width = row.getInt("bitwidth");
        // Alloy's string parser writes a new temp file until JVM exit for each
        // attempt. Supply a fresh mutable file map instead, with imports rooted
        // beside the bundled Alloy models (including util/ordering).
        String path = Util.canon(Util.jarPrefix() + "models/aod.als");
        var files = new HashMap<String,String>();
        files.put(path, row.getString("source"));
        module = CompUtil.parseEverything_fromFile(A4Reporter.NOP, files, path);
        original = module.getAllCommands().stream().filter(c -> c.check && c.label.equals("correct")).findFirst().orElseThrow();
        String pred = row.getString("predicate");
        student = expr(pred);
        oracle = expr(pred+"c");
        facts = module.getAllReachableFacts();
        temporal = CompUtil.isTemporalModel(module.getAllReachableSigs(), original) ||
                ((ExprCall)student.deNOP()).fun.getBody().hasTemporal() ||
                ((ExprCall)oracle.deNOP()).fun.getBody().hasTemporal();
        for (Sig s : module.getAllReachableSigs()) if (s.label.startsWith("this/")) {
            String name = shortName(s);
            sigs.put(name,s);
            for (Sig.Field f:s.getFields()) fields.put(name+"."+f.label, f);
        }
        ordered = sigs.containsKey("Grade")?"Grade":sigs.containsKey("Position")?"Position":null;
        first = ordered == null ? null : expr("ordering/first");
        next = ordered == null ? null : expr("ordering/next");
    }
    static String shortName(Sig s) { return s.label.substring(s.label.lastIndexOf('/')+1); }
    Expr expr(String s) throws Exception { return CompUtil.parseOneExpression_fromString(module,s); }
    JSONObject schema() {
        JSONArray ss=new JSONArray(), fs=new JSONArray();
        sigs.forEach((name,s)->{
            List<String> parents = s instanceof Sig.SubsetSig child ?
                child.parents.stream().map(World::shortName).toList() :
                s.isTopLevel() ? List.of() : List.of(shortName(((Sig.PrimSig)s).parent));
            ss.put(new JSONObject().put("name",name).put("parents",parents)
                .put("kind",s instanceof Sig.SubsetSig?"in":parents.isEmpty()?"top":"extends")
                .put("abstract",s.isAbstract!=null).put("variable",s.isVariable!=null)
                .put("ordered",name.equals(ordered))
                .put("mult",s.isOne!=null?"one":s.isLone!=null?"lone":s.isSome!=null?"some":"set"));
        });
        fields.forEach((name,f)->fs.put(new JSONObject().put("name",name).put("variable",f.isVariable!=null)
            .put("types",f.type().fold().get(0).stream().map(World::shortName).toList())));
        return new JSONObject().put("scope",scope).put("bitwidth",width).put("temporal",temporal)
            .put("maxSteps",temporal?10:1).put("sigs",ss).put("fields",fs);
    }
    A4Solution solve(Expr condition) throws Exception {
        Expr goal = facts.and(condition);
        if (temporal) goal = goal.and(ExprConstant.TRUE.after());
        Command c = original;
        var run = new Command(c.pos,c.nameExpr,c.label,false,scope,width,c.maxseq,c.minprefix,c.maxprefix,
            c.expects,c.scope,c.additionalExactScopes,c.commandKeyword,goal,null);
        var opt = new A4Options();
        opt.noOverflow = false;
        return TranslateAlloyToKodkod.execute_command(A4Reporter.NOP,module.getAllReachableSigs(),run,opt);
    }
    JSONObject snapshot(A4Solution s) throws Exception {
        // Expose the ordering by naming the least atom $0 and its successors $1, $2, ...
        Map<String,String> rename = new HashMap<>();
        if (ordered!=null) {
            String a = ((A4TupleSet)s.eval(first)).iterator().next().atom(0);
            Map<String,String> successors = new HashMap<>();
            for (A4Tuple t:(A4TupleSet)s.eval(next)) successors.put(t.atom(0),t.atom(1));
            for(int i=0;i<scope;i++) {
                rename.put(Objects.requireNonNull(a),ordered+"$"+i);
                a=successors.get(a);
            }
        }
        JSONArray frames = new JSONArray();
        for (int k=0;k<Math.max(1,s.getTraceLength());k++) {
            JSONObject frame = new JSONObject();
            for (var e:sigs.entrySet()) {
                JSONArray values=new JSONArray();
                for (A4Tuple t:s.eval(e.getValue(),k)) values.put(rename.getOrDefault(t.atom(0),t.atom(0)));
                frame.put(e.getKey(),values);
            }
            for (var e:fields.entrySet()) {
                JSONArray values=new JSONArray();
                for (A4Tuple t:s.eval(e.getValue(),k)) {
                    JSONArray tuple=new JSONArray();
                    for(int i=0;i<t.arity();i++) tuple.put(rename.getOrDefault(t.atom(i),t.atom(i)));
                    values.put(tuple);
                }
                frame.put(e.getKey(),values);
            }
            frames.put(frame);
        }
        return new JSONObject().put("frames",frames).put("loop",Math.max(0,s.getLoopState()));
    }
}
