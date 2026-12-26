import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export default function AnswerMarkdown({ text }: { text: string }) {
  return (
    <Markdown
      skipHtml
      remarkPlugins={[remarkGfm]}
      components={{ img: () => null, a: ({ children }) => <span>{children}</span> }}
    >
      {text}
    </Markdown>
  );
}
