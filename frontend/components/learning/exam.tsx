import { num } from "@/lib/format";
import type { Exam } from "./model";

export function ExamLine({ exam: e }: { exam: Exam }) {
  return (
    <div className="space-y-1">
      <p>
        <span className="font-semibold">Examen de lo aprendido.</span> Con el cambio acierta {num(e.after)} de {num(e.cases)}{" "}
        {e.cases === 1 ? "documento" : "documentos"} que la IA no había visto. Sin él, {num(e.before)} de {num(e.cases)}.
        {e.lost > 0 && ` No se han podido abrir ${num(e.lost)}.`}
      </p>
      {!e.passed && <p className="font-medium text-bad">No aprueba. {e.why}.</p>}
    </div>
  );
}
