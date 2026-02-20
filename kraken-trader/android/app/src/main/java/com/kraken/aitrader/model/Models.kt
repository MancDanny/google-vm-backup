package com.kraken.aitrader.model

import com.google.gson.annotations.SerializedName

// ── API Status Response ─────────────────────────────────

data class BotStatus(
    val status: String = "unknown",
    val balance: Double = 0.0,
    val position: Position? = null,
    @SerializedName("daily_pnl") val dailyPnl: DailyPnl? = null,
    @SerializedName("api_cost") val apiCost: ApiCost? = null
)

// ── API Cost Tracking ───────────────────────────────────

data class ApiCost(
    @SerializedName("session_calls") val sessionCalls: Int = 0,
    @SerializedName("session_cost_usd") val sessionCostUsd: Double = 0.0,
    @SerializedName("all_time_calls") val allTimeCalls: Int = 0,
    @SerializedName("all_time_cost_usd") val allTimeCostUsd: Double = 0.0,
    @SerializedName("avg_cost_per_call") val avgCostPerCall: Double = 0.0,
    val model: String = "",
    @SerializedName("today_cost") val todayCost: Double = 0.0,
    @SerializedName("week_cost") val weekCost: Double = 0.0,
    @SerializedName("month_cost") val monthCost: Double = 0.0
)

// ── Position ────────────────────────────────────────────

data class Position(
    val id: Int = 0,
    val pair: String = "",
    val direction: String = "",
    @SerializedName("entry_price") val entryPrice: Double = 0.0,
    @SerializedName("stop_loss") val stopLoss: Double = 0.0,
    @SerializedName("take_profit") val takeProfit: Double = 0.0,
    val leverage: Int = 1,
    @SerializedName("size_usd") val sizeUsd: Double = 0.0,
    val status: String = "open",
    @SerializedName("opened_at") val openedAt: String = "",
    @SerializedName("exit_before") val exitBefore: String? = null,
    @SerializedName("kraken_order_id") val krakenOrderId: String? = null
) {
    fun unrealizedPnl(currentPrice: Double): Double {
        return if (direction == "short") {
            (entryPrice - currentPrice) / entryPrice * sizeUsd * leverage
        } else {
            (currentPrice - entryPrice) / entryPrice * sizeUsd * leverage
        }
    }
}

// ── Trade History ───────────────────────────────────────

data class Trade(
    val id: Int = 0,
    val pair: String = "",
    val direction: String = "",
    @SerializedName("entry_price") val entryPrice: Double = 0.0,
    @SerializedName("close_price") val closePrice: Double = 0.0,
    val leverage: Int = 1,
    @SerializedName("size_usd") val sizeUsd: Double = 0.0,
    val pnl: Double = 0.0,
    val fees: Double = 0.0,
    @SerializedName("opened_at") val openedAt: String = "",
    @SerializedName("closed_at") val closedAt: String = "",
    @SerializedName("duration_minutes") val durationMinutes: Double = 0.0,
    @SerializedName("close_reason") val closeReason: String = "",
    @SerializedName("claude_confidence") val claudeConfidence: Double? = null
)

// ── Trade Stats ─────────────────────────────────────────

data class TradeStats(
    @SerializedName("total_trades") val totalTrades: Int = 0,
    val wins: Int = 0,
    val losses: Int = 0,
    @SerializedName("total_pnl") val totalPnl: Double = 0.0,
    @SerializedName("avg_pnl") val avgPnl: Double = 0.0,
    @SerializedName("best_trade") val bestTrade: Double = 0.0,
    @SerializedName("worst_trade") val worstTrade: Double = 0.0,
    @SerializedName("win_rate") val winRate: Double = 0.0,
    @SerializedName("avg_duration_min") val avgDurationMin: Double = 0.0
)

// ── Daily P&L ───────────────────────────────────────────

data class DailyPnl(
    val date: String = "",
    @SerializedName("total_pnl") val totalPnl: Double = 0.0,
    @SerializedName("trade_count") val tradeCount: Int = 0,
    @SerializedName("win_count") val winCount: Int = 0,
    @SerializedName("loss_count") val lossCount: Int = 0
)

// ── Claude Log ──────────────────────────────────────────

data class ClaudeLog(
    val id: Int = 0,
    val timestamp: String = "",
    val pair: String? = null,
    @SerializedName("trigger_reason") val triggerReason: String = "",
    val action: String = "",
    val confidence: Double = 0.0,
    val reasoning: String = "",
    val executed: Int = 0,
    @SerializedName("tokens_used") val tokensUsed: Int = 0
)

// ── Candle Data ─────────────────────────────────────────

data class Candle(
    val timestamp: Long = 0,
    val open: Double = 0.0,
    val high: Double = 0.0,
    val low: Double = 0.0,
    val close: Double = 0.0,
    val volume: Double = 0.0
)

data class Indicators(
    val rsi: Double? = null,
    @SerializedName("bb_upper") val bbUpper: Double? = null,
    @SerializedName("bb_middle") val bbMiddle: Double? = null,
    @SerializedName("bb_lower") val bbLower: Double? = null,
    @SerializedName("ema_fast") val emaFast: Double? = null,
    @SerializedName("ema_slow") val emaSlow: Double? = null
)

data class PriceData(
    val candles: List<Candle> = emptyList(),
    val indicators: Indicators? = null
)

// ── Generic API Response ────────────────────────────────

data class ActionResult(
    val success: Boolean = false,
    val cancelled: Int = 0
)
