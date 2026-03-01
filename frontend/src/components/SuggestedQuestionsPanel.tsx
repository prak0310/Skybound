import { useAppStore } from "../api/store";

export default function SuggestedQuestionsPanel() {
  const questions = useAppStore((s) => s.questions);
  return (
    <div className="card">
      <h3>Suggested Questions (next best)</h3>
      {questions.length === 0 ? (
        <div className="muted">Questions will update as details are extracted.</div>
      ) : (
        <ol style={{ margin: 0, paddingLeft: 18 }}>
          {questions.map((q, i) => (
            <li key={i} style={{ marginBottom: 8 }}>
              {q}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

