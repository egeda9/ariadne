/** Starting points for the query bar — the questions people actually ask.
 *
 * `$org` is a query parameter the server binds to the active organization — no
 * tenant id is ever written into a query, here or by the client. Templates that
 * list or count should use it: tenancy is applied to *node* results only after
 * the query runs, which both under-reports (a LIMIT is spent on other tenants'
 * rows before they are filtered) and, for a table of scalars, does not apply at
 * all. `WHERE x.orgId = $org` is scoped correctly and stays correct when you
 * switch organizations.
 */
export interface CypherTemplate {
  name: string;
  query: string;
}

export const CYPHER_TEMPLATES: CypherTemplate[] = [
  {
    name: "Active sessions, newest first",
    query:
      "MATCH (s:Session)\nWHERE s.orgId = $org AND s.messageCount > 0" +
      "\nRETURN s ORDER BY s.startedAt DESC LIMIT 50",
  },
  {
    name: "Active sessions with message counts  (table)",
    query:
      "MATCH (s:Session)\nWHERE s.orgId = $org AND s.messageCount > 0" +
      "\nRETURN coalesce(s.displayTitle, s.title) AS title," +
      " s.messageCount AS messages,\n       s.startedAt AS started," +
      " s.endedAt AS ended, s.gitBranch AS branch\nORDER BY s.startedAt DESC LIMIT 50",
  },
  {
    name: "Text: find in all sessions",
    query:
      "MATCH (m:Message)-[:IN_SESSION]->(s:Session)\nWHERE toLower(m.text) CONTAINS toLower('YOUR TEXT')\nRETURN m, s LIMIT 30",
  },
  {
    name: "Text: find within a session",
    query:
      "MATCH (m:Message)-[:IN_SESSION]->(s:Session)\nWHERE s.title CONTAINS 'SESSION TITLE'\n  AND toLower(m.text) CONTAINS toLower('YOUR TEXT')\nRETURN m, s",
  },
  {
    name: "Fixes touching a file",
    query: "MATCH (f:Fix)-[:TOUCHES]->(e:Entity)\nWHERE e.name CONTAINS 'file.cs'\nRETURN f, e",
  },
  {
    name: "All knowledge (fixes/decisions/notes)",
    query: "MATCH (k:Knowledge) RETURN k",
  },
  {
    name: "Knowledge from a session",
    query:
      "MATCH (k:Knowledge)-[:FROM_SESSION]->(s:Session)\nWHERE s.title CONTAINS 'SESSION TITLE'\nRETURN k, s",
  },
  {
    name: "Items re-categorized by hand  (table)",
    query:
      "MATCH (k:Knowledge)\nWHERE k.recategorized IS NOT NULL\nRETURN k.id, labels(k) AS labels, k.carried",
  },
  {
    name: "A session's messages",
    query:
      "MATCH (m:Message)-[:IN_SESSION]->(s:Session)\nWHERE s.title CONTAINS 'SESSION TITLE'\nRETURN m, s",
  },
  {
    name: "Files shared across sessions  (table)",
    query:
      "MATCH (s:Session)<-[:IN_SESSION]-(:Message)-[:TOUCHED]->(f:Entity {kind:'file'})\nRETURN f.name, count(DISTINCT s) AS sessions ORDER BY sessions DESC LIMIT 20",
  },
  {
    name: "Sessions per project  (table)",
    query:
      "MATCH (p:Project)<-[:IN_PROJECT]-(s:Session)\nRETURN p.name, count(s) AS sessions ORDER BY sessions DESC",
  },
];
