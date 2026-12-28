package notes;

import com.tngtech.archunit.core.importer.ClassFileImporter;
import org.junit.jupiter.api.Test;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

class NotesArchitectureTest {
    @Test
    void noteIsIndependentOfTheHttpAndJsonLibraries() {
        var model = new ClassFileImporter().importClasses(NotesController.Note.class);

        noClasses().should().dependOnClassesThat()
                .resideInAnyPackage("org.springframework..", "jakarta.servlet..", "com.fasterxml.jackson..")
                .because("поля заметки должны быть доступны без веб-стека")
                .check(model);
    }
}
