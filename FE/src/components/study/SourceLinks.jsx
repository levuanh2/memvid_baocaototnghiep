import { useEffect, useState } from "react";
import ReaderPane from "../Layout/ReaderPane";
import Modal from "../ui/Modal";
import { getQuiz } from "../../utils/studyApi";

function SourceReader({ documentId, quizId, chunkId }) {
  const [resolved, setResolved] = useState(documentId || null);
  useEffect(() => {
    if (documentId || !quizId) return;
    let active = true;
    getQuiz(quizId).then((quiz) => {
      if (active) setResolved(quiz?.quiz_id === quizId && quiz.document_id || false);
    }).catch(() => { if (active) setResolved(false); });
    return () => { active = false; };
  }, [documentId, quizId]);

  if (!resolved) return <p role="status">{resolved === null && quizId
    ? "Đang tìm tài liệu…" : "Không còn truy cập được nguồn này."}</p>;
  return (
    <div style={{ height: "65vh" }}>
      <ReaderPane active studySource={{ documentId: resolved, chunkId }} />
    </div>
  );
}

export default function SourceLinks({ chunkIds, documentId, quizId }) {
  const [selected, setSelected] = useState(null);
  const ids = [...new Set((chunkIds || []).filter(Boolean))];
  if (!ids.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 mt-2">
      <span className="text-small text-text-secondary">Nguồn</span>
      {ids.map((id, index) => (
        <button key={id} type="button" className="btn-secondary text-small"
          aria-label={`Mở đoạn nguồn ${index + 1} trong ${ids.length}`} onClick={() => setSelected(id)}>
          {index + 1}
        </button>
      ))}
      {ids.includes(selected) && (
        <Modal title="Đọc nguồn" onClose={() => setSelected(null)}>
          <SourceReader key={JSON.stringify([documentId, quizId, selected])}
            documentId={documentId} quizId={quizId} chunkId={selected} />
        </Modal>
      )}
    </div>
  );
}
