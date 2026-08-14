/** Scalar Cypher columns, as a table. */
interface Props {
  rows: Record<string, unknown>[];
}

export function ResultTable({ rows }: Props) {
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];

  return (
    <section className="table-wrap">
      <h2 className="panel__title">
        {rows.length} row{rows.length === 1 ? "" : "s"}
      </h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column}>{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 100).map((row, index) => (
              <tr key={index}>
                {columns.map((column) => (
                  <td key={column}>
                    {row[column] === null || row[column] === undefined
                      ? ""
                      : String(row[column]).slice(0, 140)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
