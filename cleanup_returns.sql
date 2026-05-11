-- Check all pending return requests
SELECT id, user_name, item_name, item_type, quantity, status, created_at 
FROM requests 
WHERE request_type = 'return' AND status = 'Pending'
ORDER BY item_name, item_type, created_at;

-- Create a temporary table with the IDs to keep (most recent for each item/user combo)
CREATE TEMPORARY TABLE IF NOT EXISTS keep_ids AS
SELECT MAX(id) as keep_id
FROM requests 
WHERE request_type = 'return' AND status = 'Pending'
GROUP BY user_id, item_name, item_type;

-- Delete all pending return requests except the most recent ones
DELETE FROM requests 
WHERE request_type = 'return' 
  AND status = 'Pending'
  AND id NOT IN (SELECT keep_id FROM keep_ids);

-- Drop the temporary table
DROP TEMPORARY TABLE IF EXISTS keep_ids;

-- Verify cleanup
SELECT COUNT(*) as remaining_pending_returns 
FROM requests 
WHERE request_type = 'return' AND status = 'Pending';
