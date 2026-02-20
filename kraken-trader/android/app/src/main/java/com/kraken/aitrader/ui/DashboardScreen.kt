package com.kraken.aitrader.ui

import androidx.compose.animation.*
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kraken.aitrader.model.*

// ── Color Theme ─────────────────────────────────────────
val KrakenDark = Color(0xFF0D1117)
val KrakenSurface = Color(0xFF161B22)
val KrakenCard = Color(0xFF1C2333)
val KrakenPurple = Color(0xFF7B61FF)
val ProfitGreen = Color(0xFF00D4AA)
val LossRed = Color(0xFFFF4757)
val TextPrimary = Color(0xFFE6EDF3)
val TextSecondary = Color(0xFF8B949E)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(state: DashboardState, onAction: (DashboardAction) -> Unit) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("KrakenAI", fontWeight = FontWeight.Bold, color = KrakenPurple)
                        Spacer(Modifier.width(8.dp))
                        ConnectionDot(state.isConnected)
                    }
                },
                actions = {
                    IconButton(onClick = { onAction(DashboardAction.Refresh) }) {
                        Icon(Icons.Default.Refresh, "Refresh", tint = TextSecondary)
                    }
                    IconButton(onClick = { onAction(DashboardAction.OpenSettings) }) {
                        Icon(Icons.Default.Settings, "Settings", tint = TextSecondary)
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = KrakenDark
                )
            )
        },
        containerColor = KrakenDark
    ) { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            // Error banner
            state.error?.let { error ->
                item {
                    ErrorBanner(error)
                }
            }

            // Balance card
            item {
                BalanceCard(state.balance, state.dailyPnl)
            }

            // Active position card
            item {
                if (state.position != null) {
                    PositionCard(state.position, onAction)
                } else {
                    NoPositionCard()
                }
            }

            // Stats card
            state.stats?.let { stats ->
                if (stats.totalTrades > 0) {
                    item { StatsCard(stats) }
                }
            }

            // API cost card
            state.apiCost?.let { cost ->
                item { ApiCostCard(cost) }
            }

            // Recent Claude decisions
            if (state.claudeLogs.isNotEmpty()) {
                item {
                    Text(
                        "Claude Decisions",
                        color = TextPrimary,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 16.sp,
                        modifier = Modifier.padding(top = 8.dp)
                    )
                }
                items(state.claudeLogs.take(3)) { log ->
                    ClaudeLogCard(log)
                }
            }

            // Recent trades
            if (state.recentTrades.isNotEmpty()) {
                item {
                    Text(
                        "Recent Trades",
                        color = TextPrimary,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 16.sp,
                        modifier = Modifier.padding(top = 8.dp)
                    )
                }
                items(state.recentTrades.take(5)) { trade ->
                    TradeCard(trade)
                }
            }

            // Bottom spacer
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}

// ── Components ──────────────────────────────────────────

@Composable
fun ConnectionDot(isConnected: Boolean) {
    Box(
        modifier = Modifier
            .size(8.dp)
            .clip(CircleShape)
            .background(if (isConnected) ProfitGreen else LossRed)
    )
}

@Composable
fun ErrorBanner(message: String) {
    Card(
        colors = CardDefaults.cardColors(containerColor = LossRed.copy(alpha = 0.15f)),
        shape = RoundedCornerShape(12.dp)
    ) {
        Row(
            modifier = Modifier.padding(12.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(Icons.Default.Warning, null, tint = LossRed, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(8.dp))
            Text(message, color = LossRed, fontSize = 13.sp)
        }
    }
}

@Composable
fun BalanceCard(balance: Double, dailyPnl: DailyPnl?) {
    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(20.dp)) {
            Text("Balance", color = TextSecondary, fontSize = 13.sp)
            Text(
                "$${String.format("%.2f", balance)}",
                color = TextPrimary,
                fontSize = 32.sp,
                fontWeight = FontWeight.Bold
            )
            dailyPnl?.let { pnl ->
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val pnlColor = if (pnl.totalPnl >= 0) ProfitGreen else LossRed
                    val prefix = if (pnl.totalPnl >= 0) "+" else ""
                    Text(
                        "Today: ${prefix}$${String.format("%.2f", pnl.totalPnl)}",
                        color = pnlColor,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Medium
                    )
                    Spacer(Modifier.width(12.dp))
                    Text(
                        "${pnl.tradeCount} trades",
                        color = TextSecondary,
                        fontSize = 13.sp
                    )
                }
            }
        }
    }
}

@Composable
fun PositionCard(position: Position, onAction: (DashboardAction) -> Unit) {
    val isShort = position.direction == "short"
    val dirColor = if (isShort) LossRed else ProfitGreen

    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(20.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        if (isShort) "SHORT" else "LONG",
                        color = dirColor,
                        fontWeight = FontWeight.Bold,
                        fontSize = 14.sp
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(
                        position.pair,
                        color = TextPrimary,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 16.sp
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        "${position.leverage}x",
                        color = KrakenPurple,
                        fontSize = 13.sp
                    )
                }

                // Close button
                TextButton(
                    onClick = { onAction(DashboardAction.ClosePosition) },
                    colors = ButtonDefaults.textButtonColors(contentColor = LossRed)
                ) {
                    Text("CLOSE", fontWeight = FontWeight.Bold, fontSize = 12.sp)
                }
            }

            Spacer(Modifier.height(12.dp))

            // Entry / SL / TP
            Row(modifier = Modifier.fillMaxWidth()) {
                LabelValue("Entry", "$${String.format("%.2f", position.entryPrice)}", Modifier.weight(1f))
                LabelValue("Stop", "$${String.format("%.2f", position.stopLoss)}", Modifier.weight(1f), LossRed)
                LabelValue("Target", "$${String.format("%.2f", position.takeProfit)}", Modifier.weight(1f), ProfitGreen)
            }
        }
    }
}

@Composable
fun NoPositionCard() {
    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Icon(
                Icons.Default.Search,
                null,
                tint = TextSecondary,
                modifier = Modifier.size(32.dp)
            )
            Spacer(Modifier.height(8.dp))
            Text("No Open Position", color = TextPrimary, fontWeight = FontWeight.Medium)
            Text(
                "Claude is scanning for setups...",
                color = TextSecondary,
                fontSize = 13.sp
            )
        }
    }
}

@Composable
fun StatsCard(stats: TradeStats) {
    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(20.dp)) {
            Text("Performance", color = TextPrimary, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(12.dp))
            Row(modifier = Modifier.fillMaxWidth()) {
                LabelValue("Win Rate", "${String.format("%.1f", stats.winRate)}%", Modifier.weight(1f))
                LabelValue("Total P&L",
                    "${if (stats.totalPnl >= 0) "+" else ""}$${String.format("%.2f", stats.totalPnl)}",
                    Modifier.weight(1f),
                    if (stats.totalPnl >= 0) ProfitGreen else LossRed
                )
                LabelValue("Trades", "${stats.totalTrades}", Modifier.weight(1f))
            }
            Spacer(Modifier.height(8.dp))
            Row(modifier = Modifier.fillMaxWidth()) {
                LabelValue("Best", "+$${String.format("%.2f", stats.bestTrade)}", Modifier.weight(1f), ProfitGreen)
                LabelValue("Worst", "$${String.format("%.2f", stats.worstTrade)}", Modifier.weight(1f), LossRed)
                LabelValue("Avg", "$${String.format("%.2f", stats.avgPnl)}", Modifier.weight(1f))
            }
        }
    }
}

@Composable
fun ApiCostCard(cost: ApiCost) {
    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(20.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("Claude API Cost", color = TextPrimary, fontWeight = FontWeight.SemiBold)
                // Show model name as badge
                val modelShort = when {
                    cost.model.contains("opus") -> "OPUS"
                    cost.model.contains("sonnet") -> "SONNET"
                    cost.model.contains("haiku") -> "HAIKU"
                    else -> "?"
                }
                val modelColor = when (modelShort) {
                    "OPUS" -> KrakenPurple
                    "SONNET" -> Color(0xFF3B82F6)
                    "HAIKU" -> ProfitGreen
                    else -> TextSecondary
                }
                Text(
                    modelShort,
                    color = modelColor,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold
                )
            }
            Spacer(Modifier.height(12.dp))
            Row(modifier = Modifier.fillMaxWidth()) {
                LabelValue(
                    "Today",
                    "$${String.format("%.3f", cost.todayCost)}",
                    Modifier.weight(1f)
                )
                LabelValue(
                    "This Week",
                    "$${String.format("%.2f", cost.weekCost)}",
                    Modifier.weight(1f)
                )
                LabelValue(
                    "This Month",
                    "$${String.format("%.2f", cost.monthCost)}",
                    Modifier.weight(1f)
                )
            }
            Spacer(Modifier.height(8.dp))
            Row(modifier = Modifier.fillMaxWidth()) {
                LabelValue(
                    "Total Calls",
                    "${cost.allTimeCalls}",
                    Modifier.weight(1f)
                )
                LabelValue(
                    "Avg/Call",
                    "$${String.format("%.4f", cost.avgCostPerCall)}",
                    Modifier.weight(1f)
                )
                LabelValue(
                    "All Time",
                    "$${String.format("%.2f", cost.allTimeCostUsd)}",
                    Modifier.weight(1f)
                )
            }
        }
    }
}

@Composable
fun ClaudeLogCard(log: ClaudeLog) {
    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(12.dp)
    ) {
        Row(modifier = Modifier.padding(14.dp)) {
            // Brain icon
            Text("🧠", fontSize = 20.sp)
            Spacer(Modifier.width(10.dp))
            Column(modifier = Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        log.action.uppercase().replace("_", " "),
                        color = when {
                            log.action.contains("short") -> LossRed
                            log.action.contains("long") -> ProfitGreen
                            log.action == "no_trade" -> TextSecondary
                            else -> KrakenPurple
                        },
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(
                        log.pair ?: "",
                        color = TextSecondary,
                        fontSize = 12.sp
                    )
                }
                Text(
                    log.reasoning,
                    color = TextSecondary,
                    fontSize = 12.sp,
                    maxLines = 2
                )
            }
            // Confidence
            Text(
                "${(log.confidence * 100).toInt()}%",
                color = if (log.confidence >= 0.7) ProfitGreen else TextSecondary,
                fontWeight = FontWeight.Bold,
                fontSize = 14.sp
            )
        }
    }
}

@Composable
fun TradeCard(trade: Trade) {
    val isProfitable = trade.pnl > 0
    Card(
        colors = CardDefaults.cardColors(containerColor = KrakenCard),
        shape = RoundedCornerShape(12.dp)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(14.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // Direction indicator
            Box(
                modifier = Modifier
                    .size(36.dp)
                    .clip(CircleShape)
                    .background(if (isProfitable) ProfitGreen.copy(0.15f) else LossRed.copy(0.15f)),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    if (trade.direction == "short") Icons.Default.TrendingDown else Icons.Default.TrendingUp,
                    null,
                    tint = if (isProfitable) ProfitGreen else LossRed,
                    modifier = Modifier.size(18.dp)
                )
            }

            Spacer(Modifier.width(12.dp))

            Column(modifier = Modifier.weight(1f)) {
                Text(
                    "${trade.direction.uppercase()} ${trade.pair}",
                    color = TextPrimary,
                    fontWeight = FontWeight.Medium,
                    fontSize = 14.sp
                )
                Text(
                    "${trade.durationMinutes.toInt()}min • ${trade.closeReason}",
                    color = TextSecondary,
                    fontSize = 12.sp
                )
            }

            Text(
                "${if (isProfitable) "+" else ""}$${String.format("%.2f", trade.pnl)}",
                color = if (isProfitable) ProfitGreen else LossRed,
                fontWeight = FontWeight.Bold,
                fontSize = 15.sp
            )
        }
    }
}

@Composable
fun LabelValue(
    label: String,
    value: String,
    modifier: Modifier = Modifier,
    valueColor: Color = TextPrimary
) {
    Column(modifier = modifier) {
        Text(label, color = TextSecondary, fontSize = 11.sp)
        Text(value, color = valueColor, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
    }
}

// ── Actions ─────────────────────────────────────────────

sealed class DashboardAction {
    object Refresh : DashboardAction()
    object ClosePosition : DashboardAction()
    object CancelOrders : DashboardAction()
    object OpenSettings : DashboardAction()
}
