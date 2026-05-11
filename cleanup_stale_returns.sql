-- Cleanup script for stale return requests
-- Run this to identify and clean up return requests that no longer have valid corresponding borrowed items

-- First, let's see what stale return requests exist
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
ORDER BY r.created_at DESC;

-- DELETE stale return requests that have no corresponding active borrowed request
-- (Original request doesn't exist or is already fully returned)
DELETE r FROM requests r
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
    AND (orig.id IS NULL OR orig.status = 'Returned');

-- Or, to delete ALL pending return requests (nuclear option - use with caution!):
-- DELETE FROM requests WHERE request_type = 'return' AND status IN ('Pending', 'Pending Return');
