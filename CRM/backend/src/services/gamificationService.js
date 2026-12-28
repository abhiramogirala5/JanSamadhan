'use strict';
const withDepartments = require('./userDepartments');
const { supabase } = require('../config/supabase');
const notificationService = require('./notificationService');

const POINTS = { COMPLAINT_FILED:10, COMPLAINT_RESOLVED:5, UPVOTE_RECEIVED:2, DUPLICATE_VERIFIED:3, COMPLAINT_RESOLVED_OFFICER:15 };

const CITIZEN_BADGES = [
  { level:'newcomer',      min:0    },
  { level:'contributor',   min:50   },
  { level:'active_citizen',min:150  },
  { level:'champion',      min:400  },
  { level:'civic_hero',    min:1000 }
];

const GOVT_BADGES = [
  { level:'new_officer',      min:0    },
  { level:'active_officer',   min:100  },
  { level:'efficient_officer',min:300  },
  { level:'star_officer',     min:700  },
  { level:'excellence_award', min:1500 }
];

const getBadge = (pts, list) => {
  let b = list[0];
  for (const item of list) if (pts >= item.min) b = item;
  return b;
};

const PRIORITY_PTS = { critical:25, high:20, medium:15, low:10 };

const addCitizenPoints = async (userId, pts) => {
  try {
    const { data: u } = await supabase.from('users').select('points,badge_level').eq('id',userId).single();
    if (!u) return;
    const newPts = (u.points||0)+pts;
    const badge  = getBadge(newPts, CITIZEN_BADGES);
    await supabase.from('users').update({ points:newPts, badge_level:badge.level }).eq('id',userId);
    if (badge.level !== u.badge_level) {
      await notificationService.notifyBadgeUnlocked(userId, badge.level, false);
    }
  } catch (err) { console.error('addCitizenPoints:', err.message); }
};

const addOfficerPoints = async (officerId, deptId, priority, withinSLA) => {
  try {
    const { data: u } = await supabase.from('users').select('govt_points,govt_badge,complaints_resolved').eq('id',officerId).single();
    if (!u) return;
    const pts = (PRIORITY_PTS[priority]||10) + (withinSLA?10:0);
    const newPts = (u.govt_points||0)+pts;
    const badge  = getBadge(newPts, GOVT_BADGES);
    await supabase.from('users').update({ govt_points:newPts, govt_badge:badge.level, complaints_resolved:(u.complaints_resolved||0)+1 }).eq('id',officerId);
    if (badge.level !== u.govt_badge) {
      await notificationService.notifyBadgeUnlocked(officerId, badge.level, true);
    }
  } catch (err) { console.error('addOfficerPoints:', err.message); }
};

const getCitizenLeaderboard = async (limit=20) => {
  const { data, error } = await supabase.from('users')
    .select('id,points,badge_level,full_name,avatar_url')
    .eq('role','citizen').eq('is_active',true).order('points',{ascending:false}).limit(limit);
  if (error) throw error;
  return data.map(({id,points,badge_level,full_name,avatar_url}) => ({
    user_id:id, points, badge:badge_level, users:{ full_name, avatar_url }
  }));
};

// The deployed schema has no department performance table. Aggregate this month's resolutions.
const getDeptLeaderboard = async (limit=20, stateId) => {
  const now = new Date();
  const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1));
  let query = supabase.from('complaints')
    .select('department_id,priority,sla_breached,departments:department_id(name,code)')
    .eq('status','resolved').gte('updated_at', start.toISOString());
  if (stateId) query = query.eq('state_id', stateId);
  const { data, error } = await query;
  if (error) throw error;
  const totals = new Map();
  for (const {department_id,departments,priority,sla_breached} of data) {
    if (!department_id) continue;
    const row = totals.get(department_id) || { department_id, departments, complaints_resolved:0, points_earned:0 };
    row.complaints_resolved++;
    row.points_earned += (PRIORITY_PTS[priority] || 10) + (sla_breached ? 0 : 10);
    totals.set(department_id, row);
  }
  return [...totals.values()].sort((a,b) => b.points_earned - a.points_earned).slice(0, limit);
};

const getOfficerLeaderboard = async (deptId, limit=20, stateId) => {
  let q = supabase.from('users')
    .select('id,full_name,govt_points,govt_badge,complaints_resolved,department_id')
    .eq('role','officer').order('govt_points',{ascending:false}).limit(limit);
  if (stateId) q = q.eq('state_id',stateId);
  if (deptId) q = q.eq('department_id',deptId);
  const { data, error } = await q;
  if (error) throw error;
  return withDepartments(data || []);
};

module.exports = { POINTS, addCitizenPoints, addOfficerPoints, getCitizenLeaderboard, getDeptLeaderboard, getOfficerLeaderboard, CITIZEN_BADGES, GOVT_BADGES };
