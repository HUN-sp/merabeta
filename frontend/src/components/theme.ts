/** Which colour family the status bar and app bar use for each screen (read by CSS through data-theme). */
export function themeFor(screenId: string): string {
  switch (screenId) {
    case 'home': return 'home'
    case 'messages_list': case 'sms_thread': return 'sms'
    case 'chat_list': case 'chat_thread': return 'chat'
    case 'inbox': case 'email_view': return 'mail'
    case 'gallery': return 'gallery'
    case 'photo_view': case 'share_sheet': return 'viewer'
    case 'bank_home': case 'bill_details': case 'pin_screen': return 'bank'
    case 'approval_page': case 'otp_screen': return 'web'
    case 'done': return 'success'
    default: return 'plain'
  }
}
