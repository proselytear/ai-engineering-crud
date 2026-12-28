package notes;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import org.junit.jupiter.api.Test;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;

import static java.net.http.HttpRequest.BodyPublishers;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.boot.test.context.SpringBootTest.WebEnvironment.RANDOM_PORT;

@DirtiesContext
@SpringBootTest(webEnvironment = RANDOM_PORT, properties = "server.address=127.0.0.1")
class NotesE2ETest {
    @LocalServerPort int port;
    private final ObjectMapper json = new ObjectMapper();
    private final HttpClient client = HttpClient.newBuilder()
            .proxy(HttpClient.Builder.NO_PROXY)
            .connectTimeout(Duration.ofSeconds(5))
            .build();

    private String send(String method, String path, String input, int status) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path))
                .timeout(Duration.ofSeconds(5))
                .header("Content-Type", "application/json")
                .method(method, input == null ? BodyPublishers.noBody() : BodyPublishers.ofString(input))
                .build();
        var reply = client.send(request, HttpResponse.BodyHandlers.ofString());
        assertEquals(status, reply.statusCode(), method + " " + path);
        return reply.body();
    }

    @Test
    void replacingAndDeletingOneNoteLeavesItsNeighbourIntact() throws Exception {
        String created = send("POST", "/notes", """
                {"title":"Первая","body":"Было"}
                """, 201);
        assertEquals(json.readTree("""
                {"id":1,"title":"Первая","body":"Было"}
                """), json.readTree(created));
        send("POST", "/notes", """
                {"title":"Вторая","body":"Оставить"}
                """, 201);

        String replaced = send("PUT", "/notes/1", """
                {"title":"Итог","body":"  стало  "}
                """, 200);
        var expected = json.readTree("""
                {"id":1,"title":"Итог","body":"  стало  "}
                """);
        assertEquals(expected, json.readTree(replaced));
        assertEquals(expected, json.readTree(send("GET", "/notes/1", null, 200)));

        assertEquals("", send("DELETE", "/notes/1", null, 204));
        send("GET", "/notes/1", null, 404);
        assertEquals(json.readTree("""
                [{"id":2,"title":"Вторая","body":"Оставить"}]
                """), json.readTree(send("GET", "/notes", null, 200)));
    }
}
