import mysql.connector
from mysql.connector import Error

try:
    connection = mysql.connector.connect(
        host='192.168.73.132',
        port=3306,
        user='root',
        password='vG2p&mW9$uQ',
        database='mcp',
        ssl_disabled=True
    )
    if connection.is_connected():
        cursor = connection.cursor()
        # Update user privileges
        cursor.execute("GRANT ALL PRIVILEGES ON mcp.* TO 'root'@'192.168.73.1' IDENTIFIED BY 'vG2p&mW9$uQ'")
        cursor.execute("FLUSH PRIVILEGES")
        
except Error as e:
    pass
    
finally:
    if 'connection' in locals() and connection.is_connected():
        cursor.close()
        connection.close()