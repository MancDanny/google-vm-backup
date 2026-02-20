package com.kraken.aitrader.service

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import com.kraken.aitrader.MainActivity

class TradePushService : FirebaseMessagingService() {

    companion object {
        const val CHANNEL_TRADES = "trade_alerts"
        const val CHANNEL_CLAUDE = "claude_analysis"
        const val CHANNEL_WARNINGS = "warnings"
    }

    override fun onCreate() {
        super.onCreate()
        createNotificationChannels()
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val data = message.data
        val type = data["type"] ?: "trade"
        val title = data["title"] ?: "KrakenAI"
        val body = data["body"] ?: ""

        val channel = when (type) {
            "trade_open", "trade_close" -> CHANNEL_TRADES
            "claude_analysis" -> CHANNEL_CLAUDE
            "warning", "error" -> CHANNEL_WARNINGS
            else -> CHANNEL_TRADES
        }

        val icon = when (type) {
            "trade_open" -> android.R.drawable.ic_media_play
            "trade_close" -> android.R.drawable.ic_media_pause
            "warning" -> android.R.drawable.ic_dialog_alert
            else -> android.R.drawable.ic_dialog_info
        }

        showNotification(title, body, channel, icon)
    }

    override fun onNewToken(token: String) {
        // TODO: Send token to VM backend for targeted push
        super.onNewToken(token)
    }

    private fun showNotification(
        title: String,
        body: String,
        channel: String,
        icon: Int
    ) {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        }
        val pending = PendingIntent.getActivity(
            this, 0, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val notification = NotificationCompat.Builder(this, channel)
            .setSmallIcon(icon)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setContentIntent(pending)
            .setAutoCancel(true)
            .build()

        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(System.currentTimeMillis().toInt(), notification)
    }

    private fun createNotificationChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

            val tradeChannel = NotificationChannel(
                CHANNEL_TRADES, "Trade Alerts",
                NotificationManager.IMPORTANCE_HIGH
            ).apply { description = "Trade open/close notifications" }

            val claudeChannel = NotificationChannel(
                CHANNEL_CLAUDE, "Claude Analysis",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply { description = "Claude AI analysis results" }

            val warningChannel = NotificationChannel(
                CHANNEL_WARNINGS, "Warnings",
                NotificationManager.IMPORTANCE_HIGH
            ).apply { description = "Risk warnings and errors" }

            manager.createNotificationChannels(
                listOf(tradeChannel, claudeChannel, warningChannel)
            )
        }
    }
}
