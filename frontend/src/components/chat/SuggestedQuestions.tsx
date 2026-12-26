import { BrandMark } from '../Brand';
import { PanelCard } from '../layout/RightPanel';
import { useChat } from '../../hooks/useChat';

const suggestedQuestions = import.meta.env.VITE_LOCAL_V3_REVIEW==='true'?['Describe the architecture','Who authored Relay and when?', 'What does Console depend on?']:[
  'Who owns the payment service?',
  'Which issues are open?',
  'Where can I find the architecture docs?',
];

export function SuggestedQuestions({ onSelect }: { onSelect?: (question: string) => void }) {
  const { startChat } = useChat();
  return <PanelCard className="suggestions-card"><h2 className="card-heading">Try Asking</h2><div className="suggestions">{suggestedQuestions.map(question => <button key={question} onClick={() => (onSelect || startChat)(question)} className="suggestion-row"><BrandMark /><span>{question}</span></button>)}</div></PanelCard>;
}
