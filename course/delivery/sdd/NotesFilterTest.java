package notes;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.Arrays;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class NotesFilterTest {
    private final MockMvc api = MockMvcBuilders.standaloneSetup(new NotesController()).build();
    private final ObjectMapper json = new ObjectMapper();

    @BeforeEach
    void prepareNotes() throws Exception {
        create("Лето", "");
        create("Это лето", "");
        create("Осень", "лето");
        create("летом", "");
    }

    private void create(String title, String body) throws Exception {
        api.perform(post("/notes").contentType(APPLICATION_JSON)
                        .content(json.writeValueAsBytes(Map.of("title", title, "body", body))))
                .andExpect(status().isCreated());
    }

    private List<Long> ids(String q) throws Exception {
        var request = get("/notes");
        if (q != null) {
            request.param("q", q);
        }
        var response = api.perform(request).andExpect(status().isOk()).andReturn().getResponse();
        var rows = json.readValue(response.getContentAsByteArray(), NotesController.Note[].class);
        return Arrays.stream(rows).map(NotesController.Note::id).toList();
    }

    @Test
    void withoutQuery() throws Exception {
        assertEquals(List.of(1L, 2L, 3L, 4L), ids(null));
    }

    @Test
    void emptyQuery() throws Exception {
        var response = api.perform(get("/notes").param("q", "")).andReturn().getResponse();
        assertEquals(400, response.getStatus());
    }

    @Test
    void lowerCase() throws Exception {
        assertEquals(List.of(2L, 4L), ids("лето"));
    }

    @Test
    void upperCase() throws Exception {
        assertEquals(List.of(1L), ids("Лето"));
    }

    @Test
    void noMatch() throws Exception {
        assertEquals(List.of(), ids("зима"));
    }
}
