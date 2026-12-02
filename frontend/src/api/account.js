import api from './axios'

export function getEmailStatus() {
  return api.get('/v1/account/email')
}

export function getEmailPreferences() {
  return api.get('/v1/account/email/preferences')
}

export function updateEmailPreferences(preferences) {
  return api.patch('/v1/account/email/preferences', preferences)
}

export function requestEmailVerification() {
  return api.post('/v1/account/email/verification/request')
}

export function resendEmailVerification() {
  return api.post('/v1/account/email/verification/resend')
}

export function confirmEmailVerification(token) {
  return api.post('/v1/account/email/verification/confirm', { token })
}

export function requestEmailChange(newEmail) {
  return api.post('/v1/account/email/change', { new_email: newEmail })
}
