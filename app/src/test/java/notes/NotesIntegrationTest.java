package notes;

import org.junit.jupiter.api.Test;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@DirtiesContext
@SpringBootTest
@AutoConfigureMockMvc
class NotesIntegrationTest {
    @Autowired MockMvc mvc;

    @Test
    void numberIsRejectedWhereTheStringWithTheSameDigitsIsAccepted() throws Exception {
        mvc.perform(post("/notes").contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Черновик","body":"Было"}
                                """))
                .andExpect(status().isCreated());

        mvc.perform(put("/notes/1").contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Итог","body":42}
                                """))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/notes/1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value("Черновик"))
                .andExpect(jsonPath("$.body").value("Было"));

        mvc.perform(put("/notes/1").contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Итог","body":"42"}
                                """))
                .andExpect(status().isOk());
        mvc.perform(get("/notes/1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value("Итог"))
                .andExpect(jsonPath("$.body").value("42"));
    }
}
