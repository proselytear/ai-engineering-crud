package notes;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/** Уровень риска для изменения тела метода в уже согласованной версии. */
@Target(ElementType.METHOD)
@Retention(RetentionPolicy.SOURCE)
public @interface ChangeRisk {
    enum Level { LOW, HIGH }

    Level value();
}
