'use strict';
const { supabase } = require('../config/supabase');

// The deployed users table has department IDs without a PostgREST relationship.
// Resolve all IDs on the current page in one query.
module.exports = async function withDepartments(users) {
  const ids = [...new Set(users.map(user => user.department_id).filter(Boolean))];
  if (!ids.length) return users.map(user => ({ ...user, departments: null }));
  const { data, error } = await supabase.from('departments').select('id,name,code').in('id', ids);
  if (error) throw error;
  const departments = new Map(data.map(row => [row.id, row]));
  return users.map(user => ({ ...user, departments: departments.get(user.department_id) || null }));
};
