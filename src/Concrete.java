import java.util.*;
import java.io.*;
import org.json.*;
import edu.mit.csail.sdg.ast.*;
import edu.mit.csail.sdg.translator.*;
import edu.mit.csail.sdg.alloy4.XMLNode;

/** Encode the typed, validated tuple sets as Alloy instances. No user source is compiled. */
class Concrete {
    final World w;
    final Map<String,Integer> ids=new LinkedHashMap<>();
    Concrete(World world) {
        w=world;
        for(String n: List.of("seq/Int","Int","univ","String")) id(n);
        w.sigs.keySet().forEach(this::id);
        w.fields.keySet().forEach(this::id);
    }
    int id(String name) {return ids.computeIfAbsent(name, k->ids.size());}
    String tag(String element,String name,String label,String parent,String extra) {
        return "<"+element+" label=\""+label+"\" ID=\""+id(name)+"\""+
            (parent==null?"":" parentID=\""+id(parent)+"\"")+extra+">";
    }
    String atom(String value) {
        if (!value.matches("[A-Za-z][A-Za-z0-9_]*\\$[0-9]+")) throw new IllegalArgumentException("Invalid atom");
        return "<atom label=\""+value+"\"/>";
    }
    String type(String name) {return "<type ID=\""+id(name)+"\"/>";}
    String ordering() {
        if(w.ordered==null) return "";
        String ord="ordering/Ord", owner="<atom label=\"ordering/Ord$0\"/>";
        String priv=" private=\"yes\"";
        StringBuilder b=new StringBuilder(tag("sig",ord,ord,"univ",priv+" one=\"yes\"")+owner+"</sig>");
        for(String field:List.of("First","Next")) {
            b.append(tag("field",ord+"."+field,field,ord,priv));
            boolean first=field.equals("First");
            for(int i=0;i<(first?1:w.scope-1);i++)
                b.append("<tuple>"+owner+atom(w.ordered+"$"+i)+(first?"":atom(w.ordered+"$"+(i+1)))+"</tuple>");
            b.append("<types>"+type(ord)+type(w.ordered)+(first?"":type(w.ordered))+"</types></field>");
        }
        return b.toString();
    }
    String xml(JSONObject instance) {
        JSONArray frames=instance.getJSONArray("frames");
        int len=frames.length();
        StringBuilder b=new StringBuilder("<alloy>");
        for(Object obj:frames) {
            JSONObject frame=(JSONObject)obj;
            int maxseq = w.width==0 ? 0 : Math.min(w.scope,(1<<(w.width-1))-1);
            b.append("<instance bitwidth=\""+w.width+"\" maxseq=\""+maxseq+"\" mintrace=\""+(w.temporal?1:-1)+
                "\" maxtrace=\""+(w.temporal?10:-1)+"\" command=\"Example\" filename=\"\" tracelength=\""+len+
                "\" looplength=\""+(len-instance.getInt("loop"))+"\">");
            for(String n:List.of("seq/Int","Int","String","univ"))
                b.append(tag("sig",n,n,n.equals("univ")?null:n.equals("seq/Int")?"Int":"univ"," builtin=\"yes\"")+"</sig>");
            for(var e:w.sigs.entrySet()) {
                String name=e.getKey(); Sig s=e.getValue();
                String attrs=(s.isVariable!=null?" var=\"yes\"":"")+(s.isAbstract!=null?" abstract=\"yes\"":"")+
                    (s.isOne!=null?" one=\"yes\"":"")+(s.isSome!=null?" some=\"yes\"":"")+(s.isLone!=null?" lone=\"yes\"":"");
                b.append(tag("sig",name,s.label,s instanceof Sig.PrimSig p?World.shortName(p.parent):null,attrs));
                // XML lists atoms at their most specific primitive signature.
                Set<String> childAtoms=new HashSet<>();
                for(var sub:w.sigs.entrySet())
                    if(sub.getValue() instanceof Sig.PrimSig p && p.parent==s)
                        for(Object a:frame.getJSONArray(sub.getKey()))childAtoms.add((String)a);
                for(Object a:frame.getJSONArray(name))if(!childAtoms.contains(a))b.append(atom((String)a));
                if(s instanceof Sig.SubsetSig child) for(Sig parent:child.parents)b.append(type(World.shortName(parent)));
                b.append("</sig>");
            }
            for(var e:w.fields.entrySet()){
                Sig.Field f=e.getValue();
                b.append(tag("field",e.getKey(),f.label,World.shortName(f.sig),f.isVariable==null?"":" var=\"yes\""));
                for(Object tuple:frame.getJSONArray(e.getKey())){
                    b.append("<tuple>");
                    for(Object a:(JSONArray)tuple)b.append(atom((String)a));
                    b.append("</tuple>");
                }
                for(var types:f.type().fold()){
                    b.append("<types>");
                    for(Sig t:types)b.append(type(World.shortName(t)));
                    b.append("</types>");
                }
                b.append("</field>");
            }
            b.append(ordering()).append("</instance>");
        }
        return b.append("</alloy>").toString();
    }
    A4Solution read(JSONObject instance)throws Exception{
        var s=A4SolutionReader.read(w.module.getAllReachableSigs(),new XMLNode(new StringReader(xml(instance))));
        if(s.getBitwidth()!=w.width) throw new IllegalStateException("Integer width changed");
        return s;
    }
}
