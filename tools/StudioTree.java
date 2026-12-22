import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;
import edu.mit.csail.sdg.alloy4.A4Reporter;
import edu.mit.csail.sdg.alloy4.Pos;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.parser.CompUtil;

/** Resolve concrete learner occurrences. No grading predicate enters this module. */
public final class StudioTree {
    private final String src;
    private final int first;
    private final JSONArray nodes = new JSONArray();
    private final Map<ExprVar,Integer> slots = new IdentityHashMap<>();

    private StudioTree(JSONObject req) throws Exception {
        src = req.getString("source");
        first = req.getInt("offset");
        String path = new File(System.getProperty("java.io.tmpdir"), "learner.als").getAbsolutePath();
        var files = new HashMap<String,String>();
        files.put(path,src);
        var module = CompUtil.parseEverything_fromFile(A4Reporter.NOP,files,path);
        String label = "this/" + req.getString("predicate");
        for (Func f: module.getAllFunc()) {
            if (!label.equals(f.label)) continue;
            if (req.getInt("length") > 0) visit(f.getBody(),false);
            return;
        }
        throw new IllegalArgumentException("Missing learner predicate " + label);
    }

    private int[] bounds(Pos p) {
        if (p==null) return new int[]{-1,-1};
        int[] xy = p.toStartEnd(src);
        if (xy == null) return new int[]{-1,-1};
        return new int[]{xy[0]-first, xy[1]-first};
    }

    private int node(String kind,String op,String type,Pos span,Pos token,JSONArray children) {
        int[] extent=bounds(span), at=bounds(token);
        int i=nodes.length();
        nodes.put(new JSONObject().put("kind",kind).put("op",op).put("type",type)
            .put("start",extent[0]).put("end",extent[1]).put("lo",at[0]).put("hi",at[1])
            .put("children",children));
        return i;
    }

    private int decl(Decl d) {
        var children = new JSONArray();
        Pos disj=d.disjoint!=null ? d.disjoint : d.disjoint2;
        int i=node("decl",disj==null?"":"disj",type(d.expr),d.span(),disj,children);
        for (Expr v:d.names) children.put(visit(v,true));
        children.put(visit(d.expr,false));
        return i;
    }

    private static String type(Expr e) {
        Type t = e.type();
        return t.is_bool ? "bool" : t.is_int() ? "int" : "rel"+t.arity();
    }

    private int visit(Expr input, boolean declaration) {
        Expr e = input;
        // A signature, field or bound variable carries its declaration position.
        // The innermost NOOP node contains the actual use-site position.
        Pos origin = input.pos;
        while (e instanceof ExprUnary x && x.op == ExprUnary.Op.NOOP) {
            origin = x.pos;
            e=x.sub;
        }
        var children = new JSONArray();
        String ty=type(e);
        int i;
        if (e instanceof ExprBinary b) {
            i=node("binary",b.op.toString(),ty,b.span(),b.pos,children);
            children.put(visit(b.left,false)).put(visit(b.right,false));
        } else if(e instanceof ExprList list) {
            i=node("list",list.op.toString().toLowerCase(Locale.ROOT),ty,list.span(),list.pos,children);
            for (Expr x:list.args) children.put(visit(x,false));
        } else if(e instanceof ExprUnary u) {
            String op=u.op.toString().replace(" of","");
            if (u.op==ExprUnary.Op.ONEOF && u.pos.equals(u.sub.pos)) return visit(u.sub,false);
            i=node("unary",op,ty,u.span(),u.pos,children);
            children.put(visit(u.sub,false));
        } else if(e instanceof ExprQt q) {
            i=node("binding",q.op.toString(),ty,q.span(),q.pos,children);
            for(Decl d:q.decls) children.put(decl(d));
            children.put(visit(q.sub,false));
        } else if(e instanceof ExprLet l) {
            i=node("let","let",ty,l.span(),l.pos,children);
            children.put(visit(l.var,true)).put(visit(l.expr,false)).put(visit(l.sub,false));
        } else if(e instanceof ExprITE t) {
            i=node("ite","if-then-else",ty,t.span(),t.pos,children);
            children.put(visit(t.cond,false)).put(visit(t.left,false)).put(visit(t.right,false));
        } else if(e instanceof ExprCall call) {
            i=node("call","",ty,call.span(),call.pos,children);
            nodes.getJSONObject(i).put("name",call.fun.label);
            for(Expr a:call.args) children.put(visit(a,false));
        } else if(e instanceof ExprVar v) {
            if (declaration) slots.put(v,slots.size());
            int slot=Objects.requireNonNull(slots.get(v),"Unbound variable "+v.label);
            i=node("variable","",ty,origin,origin,children);
            nodes.getJSONObject(i).put("name",v.label).put("declaration",declaration).put("slot",slot);
        } else if(e instanceof Sig || e instanceof Sig.Field || e instanceof ExprConstant) {
            i=node(e instanceof ExprConstant ? "constant" : "reference","",ty,origin,origin,children);
            nodes.getJSONObject(i).put("name", e instanceof ExprHasName h ? h.label : e.toString());
        } else {
            throw new IllegalArgumentException("Unhandled "+e.getClass());
        }
        return i;
    }

    public static void main(String[] args) throws Exception {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
        for(String line; (line=in.readLine())!=null;) {
            try { System.out.println(new StudioTree(new JSONObject(line)).nodes); }
            catch(Exception | StackOverflowError ex) {
                System.out.println(new JSONObject().put("error",ex.toString()));
            }
        }
    }
}
