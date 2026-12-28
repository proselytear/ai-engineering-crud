package notes;

import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class NotesUnitTest {
    private final NotesController notes = new NotesController();

    private ObjectNode fields(String title, String body) {
        return JsonNodeFactory.instance.objectNode().put("title", title).put("body", body);
    }

    @Test
    void writesReturnTheResultingNote() {
        assertEquals(new NotesController.Note(1, "Черновик", "Было"),
                notes.create(fields("Черновик", "Было")));
        assertEquals(new NotesController.Note(1, "Итог", "Стало"),
                notes.replace(1, fields("Итог", "Стало")));
    }

    @Test
    void replacementPreservesBody() {
        notes.create(fields("Черновик", "Было"));
        notes.replace(1, fields("Итог", "  строка  "));

        assertEquals("  строка  ", notes.get(1).body(), "body после PUT");
    }

    @Test
    void failedReplacementLeavesBothFieldsIntact() {
        notes.create(fields("Черновик", "Было"));
        ObjectNode invalid = fields("Итог", "Стало").putNull("body");

        var error = assertThrows(ResponseStatusException.class, () -> notes.replace(1, invalid));

        assertEquals(HttpStatus.BAD_REQUEST, error.getStatusCode());
        assertEquals("Черновик", notes.get(1).title());
        assertEquals("Было", notes.get(1).body());
    }
}
