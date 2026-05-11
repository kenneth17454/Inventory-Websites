#!/usr/bin/env python3
"""
Cleanup script for stale return requests.
Run this to identify and optionally delete return requests that no longer have valid corresponding borrowed items.
"""

import mysql.connector
from mysql.connector import Error
from datetime import datetime

def get_db_connection():
    """Create database connection"""
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='inventory',
            user='root',  # Adjust as needed
            password='',   # Adjust as needed
            port=3306
        )
        return connection
    except Error as e:
        print(f"Error connecting to database: {e}")
        return None

def find_stale_return_requests(connection):
    """Find return requests that don't have corresponding active borrowed items"""
    cursor = connection.cursor(dictionary=True)
    
    query = """
        SELECT 
            r.id AS return_request_id,
            r.user_id,
            r.user_name,
            r.item_name,
            r.item_type,
            r.quantity AS return_quantity,
            r.status AS return_status,
            r.originating_dept,
            r.receiving_dept,
            r.date_of_request,
            r.expected_return_date,
            r.created_at,
            orig.id AS original_request_id,
            orig.quantity AS original_quantity,
            orig.status AS original_status
        FROM requests r
        LEFT JOIN requests orig ON r.user_id = orig.user_id 
            AND r.item_name = orig.item_name 
            AND r.item_type = orig.item_type
            AND r.originating_dept = orig.originating_dept
            AND r.receiving_dept = orig.receiving_dept
            AND r.date_of_request = orig.date_of_request
            AND r.expected_return_date = orig.expected_return_date
            AND orig.request_type != 'return'
            AND orig.status IN ('Approved', 'Late')
        WHERE r.request_type = 'return' 
            AND r.status IN ('Pending', 'Pending Return')
        ORDER BY r.created_at DESC
    """
    
    cursor.execute(query)
    results = cursor.fetchall()
    cursor.close()
    return results

def delete_stale_return_requests(connection, dry_run=True):
    """Delete stale return requests"""
    cursor = connection.cursor()
    
    # Find stale return requests
    select_query = """
        SELECT r.id 
        FROM requests r
        LEFT JOIN requests orig ON r.user_id = orig.user_id 
            AND r.item_name = orig.item_name 
            AND r.item_type = orig.item_type
            AND r.originating_dept = orig.originating_dept
            AND r.receiving_dept = orig.receiving_dept
            AND r.date_of_request = orig.date_of_request
            AND r.expected_return_date = orig.expected_return_date
            AND orig.request_type != 'return'
            AND orig.status IN ('Approved', 'Late')
        WHERE r.request_type = 'return' 
            AND r.status IN ('Pending', 'Pending Return')
            AND orig.id IS NULL
    """
    
    cursor.execute(select_query)
    stale_ids = [row[0] for row in cursor.fetchall()]
    
    if not stale_ids:
        print("No stale return requests found.")
        cursor.close()
        return 0
    
    print(f"\nFound {len(stale_ids)} stale return request(s):")
    for rid in stale_ids:
        print(f"  - Request ID: {rid}")
    
    if dry_run:
        print(f"\n[DRY RUN] Would delete {len(stale_ids)} stale return request(s).")
        print("Run with --confirm to actually delete.")
        cursor.close()
        return 0
    
    # Actually delete
    delete_query = """
        DELETE FROM requests 
        WHERE id IN (SELECT r.id FROM (
            SELECT r.id 
            FROM requests r
            LEFT JOIN requests orig ON r.user_id = orig.user_id 
                AND r.item_name = orig.item_name 
                AND r.item_type = orig.item_type
                AND r.originating_dept = orig.originating_dept
                AND r.receiving_dept = orig.receiving_dept
                AND r.date_of_request = orig.date_of_request
                AND r.expected_return_date = orig.expected_return_date
                AND orig.request_type != 'return'
                AND orig.status IN ('Approved', 'Late')
            WHERE r.request_type = 'return' 
                AND r.status IN ('Pending', 'Pending Return')
                AND orig.id IS NULL
        ) AS r)
    """
    
    try:
        cursor.execute(delete_query)
        connection.commit()
        deleted_count = cursor.rowcount
        print(f"\nDeleted {deleted_count} stale return request(s).")
        cursor.close()
        return deleted_count
    except Error as e:
        print(f"Error deleting stale requests: {e}")
        connection.rollback()
        cursor.close()
        return 0

def main():
    import sys
    
    dry_run = '--confirm' not in sys.argv
    
    print("=" * 60)
    print("Stale Return Request Cleanup Tool")
    print("=" * 60)
    print(f"Mode: {'DRY RUN (preview only)' if dry_run else 'LIVE (will delete)'}")
    print("=" * 60)
    
    connection = get_db_connection()
    if not connection:
        print("Failed to connect to database. Exiting.")
        return 1
    
    try:
        # Find stale requests
        stale_requests = find_stale_return_requests(connection)
        
        if not stale_requests:
            print("\nNo pending return requests found.")
            return 0
        
        print(f"\nFound {len(stale_requests)} pending return request(s):")
        print("-" * 60)
        
        for req in stale_requests:
            status = "STALE" if req['original_request_id'] is None else "VALID"
            print(f"\nReturn Request #{req['return_request_id']} [{status}]")
            print(f"  User: {req['user_name']} (ID: {req['user_id']})")
            print(f"  Item: {req['item_name']} ({req['item_type']}) - Qty: {req['return_quantity']}")
            print(f"  From: {req['originating_dept']} → To: {req['receiving_dept']}")
            print(f"  Dates: Requested {req['date_of_request']}, Expected Return {req['expected_return_date']}")
            print(f"  Created: {req['created_at']}")
            if req['original_request_id']:
                print(f"  Original Request: #{req['original_request_id']} (Qty: {req['original_quantity']}, Status: {req['original_status']})")
            else:
                print(f"  Original Request: NOT FOUND (This return request is STALE)")
        
        print("\n" + "=" * 60)
        
        # Delete stale ones
        deleted = delete_stale_return_requests(connection, dry_run=dry_run)
        
        print("\nCleanup complete!")
        return 0
        
    except Error as e:
        print(f"Error: {e}")
        return 1
    finally:
        connection.close()

if __name__ == '__main__':
    exit(main())
