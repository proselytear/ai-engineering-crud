package notes;

import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import net.jqwik.api.Arbitraries;
import net.jqwik.api.Arbitrary;
import net.jqwik.api.ForAll;
import net.jqwik.api.Property;
import net.jqwik.api.Provide;

import static org.junit.jupiter.api.Assertions.assertEquals;

class NotesPropertyTest {
    @Provide
    Arbitrary<String> bodies() {
        return Arbitraries.of(" ", "А", "a", "0", "\n", "\t", "\u00a0", "е\u0308", "📝", "\"", "\\")
                .list().ofMaxSize(64)
                .map(parts -> String.join("", parts));
    }

    @Property(tries = 200, seed = "8127")
    void replacementPreservesEveryCharacter(@ForAll("bodies") String body) {
        var notes = new NotesController();
        var json = JsonNodeFactory.instance;
        notes.create(json.objectNode().put("title", "Первая").put("body", "До"));
        notes.create(json.objectNode().put("title", "Вторая").put("body", "Соседняя"));

        notes.replace(1, json.objectNode().put("title", "Итог").put("body", body));

        assertEquals(body, notes.get(1).body());
        assertEquals("Соседняя", notes.get(2).body());
    }
}
