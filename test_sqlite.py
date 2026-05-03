import sqlite3

class GraphAdapter:
    def __init__(self, db_path):
        self.conn = sqlite3.connect(db_path)
    
    def get_outgoing(self, file_node: str):
        # file_node depends on other files
        # Find all edges where source is in file_node
        # But edges has 'source_qualified' and 'target_qualified'
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT DISTINCT n.file_path
            FROM edges e
            JOIN nodes n ON e.target_qualified = n.qualified_name
            WHERE e.file_path = ? AND n.file_path != ?
        ''', (file_node, file_node))
        return [row[0] for row in cursor.fetchall()]

    def get_incoming(self, file_node: str):
        # other files depend on file_node
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT DISTINCT e.file_path
            FROM edges e
            JOIN nodes n ON e.target_qualified = n.qualified_name
            WHERE n.file_path = ? AND e.file_path != ?
        ''', (file_node, file_node))
        return [row[0] for row in cursor.fetchall()]

adapter = GraphAdapter('.code-review-graph/graph.db')
print("Outgoing from client.py:", adapter.get_outgoing('client.py'))
print("Incoming to client.py:", adapter.get_incoming('client.py'))
print("Incoming to review_core.py:", adapter.get_incoming('review_core.py'))
