"""Infrastructure layer — adapters that make the outside world satisfy a port.

Everything that knows about Neo4j, Ollama, HTTP clients or the filesystem lives
here and nowhere else. Each module implements one or more `domain.ports`
Protocols; nothing in the domain or application layers imports this package.
"""
