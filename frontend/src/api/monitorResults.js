import api from './axios'

function cleanParams(params) {
  return Object.fromEntries(
    Object.entries(params).filter(
      ([, value]) => value !== undefined && value !== null && value !== '',
    ),
  )
}

export function getMonitorResults(
  monitorId,
  {
    limit = 10,
    offset = 0,
    isSuccess,
    statusClass,
    checkedAfter,
    checkedBefore,
  } = {},
) {
  return api.get(`/v1/monitors/${encodeURIComponent(monitorId)}/results`, {
    params: cleanParams({
      limit,
      offset,
      is_success: isSuccess,
      status_class: statusClass,
      checked_after: checkedAfter,
      checked_before: checkedBefore,
    }),
  })
}

export function getMonitorResultDetail(monitorId, resultId) {
  return api.get(
    `/v1/monitors/${encodeURIComponent(monitorId)}/results/${encodeURIComponent(resultId)}`,
  )
}

export function getMonitorStatistics(monitorId) {
  return api.get(`/v1/monitors/${encodeURIComponent(monitorId)}/statistics`)
}
