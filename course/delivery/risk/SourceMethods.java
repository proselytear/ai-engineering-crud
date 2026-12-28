import com.sun.source.tree.ClassTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.util.JavacTask;
import com.sun.source.util.TreeScanner;
import com.sun.source.util.Trees;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import javax.tools.Diagnostic;
import javax.tools.DiagnosticCollector;
import javax.tools.JavaFileObject;
import javax.tools.ToolProvider;

import static java.nio.charset.StandardCharsets.UTF_8;

/** Сравнивает исходники. При разборе javac не запускает код приложения. */
public class SourceMethods {
    record Method(String risk, String source, boolean nested) {}
    record Snapshot(Map<String, Method> methods, List<String> outsideBodies) {}

    static String risk(MethodTree method) {
        var labels = method.getModifiers().getAnnotations().stream()
                .filter(a -> a.getAnnotationType().toString().equals("ChangeRisk")).toList();
        if (labels.size() != 1 || labels.get(0).getArguments().size() != 1) {
            return "UNKNOWN";
        }
        return switch (labels.get(0).getArguments().get(0).toString()) {
            case "ChangeRisk.Level.LOW" -> "LOW";
            case "ChangeRisk.Level.HIGH" -> "HIGH";
            default -> "UNKNOWN";
        };
    }

    // В локальном или анонимном классе могут быть методы со своей оценкой.
    static class NestedClass extends TreeScanner<Void, Void> {
        boolean found;

        @Override public Void visitClass(ClassTree tree, Void unused) {
            found = true;
            return null;
        }
    }

    static Snapshot parse(Path file) throws IOException {
        var source = Files.readString(file, UTF_8);
        var compiler = ToolProvider.getSystemJavaCompiler();
        var errors = new DiagnosticCollector<JavaFileObject>();
        try (var files = compiler.getStandardFileManager(errors, null, UTF_8)) {
            var task = (JavacTask) compiler.getTask(null, files, errors,
                    List.of("-proc:none", "--release", "17"), null, files.getJavaFileObjects(file));
            var unit = task.parse().iterator().next();
            if (errors.getDiagnostics().stream().anyMatch(d -> d.getKind() == Diagnostic.Kind.ERROR)
                    || !"notes".equals(String.valueOf(unit.getPackageName()))) {
                throw new IOException("Cannot parse " + file);
            }
            var positions = Trees.instance(task).getSourcePositions();
            var methods = new LinkedHashMap<String, Method>();
            var outside = new ArrayList<String>();
            int cursor = 0;
            for (var type : unit.getTypeDecls()) {
                if (!(type instanceof ClassTree cls)
                        || !cls.getSimpleName().contentEquals("NotesController")) continue;
                for (var member : cls.getMembers()) {
                    if (!(member instanceof MethodTree method)
                            || method.getReturnType() == null || method.getBody() == null) continue;
                    String key = method.getName() + method.getParameters().stream()
                            .map(p -> p.getType().toString()).collect(Collectors.joining(",", "(", ")"));
                    int start = Math.toIntExact(positions.getStartPosition(unit, method));
                    int body = Math.toIntExact(positions.getStartPosition(unit, method.getBody()));
                    int end = Math.toIntExact(positions.getEndPosition(unit, method.getBody()));
                    var nested = new NestedClass();
                    nested.scan(method.getBody(), null);
                    var info = new Method(risk(method), source.substring(start, end), nested.found);
                    if (methods.put(key, info) != null) throw new IOException("Ambiguous method");
                    // Оставляем импорты, сигнатуры, аннотации и весь прочий текст без нормализации.
                    outside.add(source.substring(cursor, body));
                    cursor = end;
                }
            }
            outside.add(source.substring(cursor));
            return new Snapshot(methods, outside);
        }
    }

    public static void main(String[] args) throws IOException {
        var base = parse(Path.of(args[0]));
        var head = parse(Path.of(args[1]));
        if (!base.outsideBodies.equals(head.outsideBodies)) System.out.println("OUTSIDE");
        var keys = new LinkedHashSet<>(base.methods.keySet());
        keys.addAll(head.methods.keySet());
        var absent = new Method("ABSENT", "", false);
        for (String key : keys) {
            var before = base.methods.getOrDefault(key, absent);
            var after = head.methods.getOrDefault(key, absent);
            if (before.equals(after)) continue;
            // Base64 сохраняет границы полей даже при переводах строки в сложном типе.
            String id = Base64.getEncoder().encodeToString(key.getBytes(UTF_8));
            System.out.printf("%s\t%s\t%s\t%b%n", id, before.risk, after.risk,
                    before.nested || after.nested);
        }
    }
}
