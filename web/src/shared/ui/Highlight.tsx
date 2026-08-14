/**
 * Highlights a search term inside text — via React nodes, not `innerHTML`, so
 * user content and query strings can never become markup.
 */
import { Fragment, useMemo } from "react";

interface Props {
  text: string;
  term?: string;
}

export function Highlight({ text, term }: Props) {
  const parts = useMemo(() => {
    const needle = term?.trim();
    if (!needle) return null;
    const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return text.split(new RegExp(`(${escaped})`, "gi"));
  }, [text, term]);

  if (!parts) return <>{text}</>;

  const needle = term!.trim().toLowerCase();
  return (
    <>
      {parts.map((part, index) =>
        part.toLowerCase() === needle ? (
          <mark key={index}>{part}</mark>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  );
}
