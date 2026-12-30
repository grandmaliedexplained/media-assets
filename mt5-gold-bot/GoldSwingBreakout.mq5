//+------------------------------------------------------------------+
//| GoldSwingBreakout.mq5                                            |
//| XAUUSD swing bot: H4 breakout in the direction of the daily      |
//| trend, ATR stop, ATR trailing stop, fixed risk per trade.        |
//| One position at a time. No grid, no martingale, no averaging.    |
//+------------------------------------------------------------------+
#property copyright "GoldSwingBreakout"
#property version   "1.00"
#property description "XAUUSD H4 breakout with daily trend filter. Test on a demo account first."

#include <Trade/Trade.mqh>

input group "Risk"
input double InpRiskPercent    = 1.0;    // Risk per trade, % of balance
input double InpMaxLeverage    = 2.0;    // Max position size, multiple of balance
input double InpMaxDrawdownPct = 20.0;   // Stop trading at this % drawdown (0 = off)
input bool   InpResetHalt      = false;  // Set true once to resume after a halt

input group "Strategy"
input int    InpEntryBars      = 60;     // Breakout length, H4 bars
input int    InpExitBars       = 30;     // Exit channel length, H4 bars
input int    InpTrendDays      = 200;    // Daily trend average, days
input int    InpAtrBars        = 20;     // ATR length, H4 bars
input double InpStopAtr        = 3.0;    // Initial and trailing stop, x ATR
input bool   InpAllowLong      = true;   // Allow buys
input bool   InpAllowShort     = true;   // Allow sells

input group "Execution"
input double InpMaxSpreadAtr   = 0.20;   // Skip entry if spread is above this x ATR
input int    InpEntryMinutes   = 60;     // Minutes after bar open in which entry is allowed
input int    InpSlippagePoints = 50;     // Max slippage, points
input long   InpMagic          = 26123001; // Magic number (unique per bot)
input bool   InpAnySymbol      = false;  // Allow a symbol not named XAU... or GOLD...

CTrade   g_trade;
int      g_maHandle  = INVALID_HANDLE;
int      g_atrHandle = INVALID_HANDLE;
datetime g_bar       = 0;      // last H4 bar evaluated
int      g_entry     = 0;      // pending entry: 1 buy, -1 sell, 0 none
bool     g_exit      = false;  // pending exit
double   g_newStop   = 0.0;    // pending trailing stop
double   g_atr       = 0.0;    // ATR of the last closed H4 bar
datetime g_retryAt   = 0;      // earliest time for the next trade request
bool     g_halted    = false;
string   g_key       = "";

//+------------------------------------------------------------------+
double RoundToTick(const double price)
{
   double tick = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tick <= 0.0)
      tick = _Point;
   return NormalizeDouble(MathRound(price / tick) * tick, _Digits);
}

//+------------------------------------------------------------------+
//| Select this bot's position. Returns 1 long, -1 short, 0 none.    |
//+------------------------------------------------------------------+
int SelectOwnPosition(ulong &ticket)
{
   ticket = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0)
         continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol)
         continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      ticket = t;
      return (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
   }
   return 0;
}

//+------------------------------------------------------------------+
//| On a netting account, another position on this symbol would be    |
//| merged with ours, so the bot must stay out.                      |
//+------------------------------------------------------------------+
bool ForeignNettingPosition()
{
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
      return false;
   if(!PositionSelect(_Symbol))
      return false;
   return PositionGetInteger(POSITION_MAGIC) != InpMagic;
}

//+------------------------------------------------------------------+
double HighestHigh(const int count, const int start)
{
   int i = iHighest(_Symbol, PERIOD_H4, MODE_HIGH, count, start);
   return (i < 0) ? 0.0 : iHigh(_Symbol, PERIOD_H4, i);
}

double LowestLow(const int count, const int start)
{
   int i = iLowest(_Symbol, PERIOD_H4, MODE_LOW, count, start);
   return (i < 0) ? 0.0 : iLow(_Symbol, PERIOD_H4, i);
}

//+------------------------------------------------------------------+
//| Deposits minus withdrawals, so cash movements are not mistaken   |
//| for profit or loss by the drawdown limit.                        |
//+------------------------------------------------------------------+
bool NetDeposits(double &total)
{
   total = 0.0;
   if(!HistorySelect(0, TimeCurrent() + 86400))
      return false;
   int n = HistoryDealsTotal();
   for(int i = 0; i < n; i++)
   {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0)
         continue;
      long type = HistoryDealGetInteger(d, DEAL_TYPE);
      if(type == DEAL_TYPE_BALANCE || type == DEAL_TYPE_CREDIT || type == DEAL_TYPE_BONUS)
         total += HistoryDealGetDouble(d, DEAL_PROFIT);
   }
   return true;
}

//+------------------------------------------------------------------+
void CheckDrawdown()
{
   if(InpMaxDrawdownPct <= 0.0 || g_halted)
      return;
   double deposits = 0.0;
   if(!NetDeposits(deposits))
      return;
   double profit = AccountInfoDouble(ACCOUNT_EQUITY) - deposits;
   string key    = g_key + "peak";
   if(!GlobalVariableCheck(key) || profit > GlobalVariableGet(key))
      GlobalVariableSet(key, profit);
   double peak = GlobalVariableGet(key);
   double base = deposits + peak;
   if(base <= 0.0)
      return;
   double dd = 100.0 * (peak - profit) / base;
   if(dd >= InpMaxDrawdownPct)
   {
      g_halted = true;
      GlobalVariableSet(g_key + "halt", 1.0);
      Alert("GoldSwingBreakout halted: drawdown limit reached. Review before resuming.");
   }
}

//+------------------------------------------------------------------+
//| Evaluate the last closed H4 bar. Returns false if data is not    |
//| ready yet, in which case it is retried on the next tick.         |
//+------------------------------------------------------------------+
bool EvaluateBar()
{
   if(Bars(_Symbol, PERIOD_H4) < InpEntryBars + InpAtrBars + 5)
      return false;

   // Daily average up to the day before the signal bar: no unfinished data.
   datetime signalTime = iTime(_Symbol, PERIOD_H4, 1);
   int dayShift = iBarShift(_Symbol, PERIOD_D1, signalTime, false);
   if(signalTime == 0 || dayShift < 0)
      return false;

   double ma[1], atr[1];
   if(CopyBuffer(g_maHandle, 0, dayShift + 1, 1, ma) != 1)
      return false;
   if(CopyBuffer(g_atrHandle, 0, 1, 1, atr) != 1)
      return false;
   if(ma[0] <= 0.0 || ma[0] == EMPTY_VALUE || atr[0] <= 0.0 || atr[0] == EMPTY_VALUE)
      return false;

   double close     = iClose(_Symbol, PERIOD_H4, 1);
   double entryHigh = HighestHigh(InpEntryBars, 2);
   double entryLow  = LowestLow(InpEntryBars, 2);
   double exitHigh  = HighestHigh(InpExitBars, 2);
   double exitLow   = LowestLow(InpExitBars, 2);
   if(close <= 0.0 || entryHigh <= 0.0 || entryLow <= 0.0 || exitHigh <= 0.0 || exitLow <= 0.0)
      return false;

   g_atr     = atr[0];
   g_entry   = 0;
   g_exit    = false;
   g_newStop = 0.0;
   g_retryAt = 0;

   CheckDrawdown();

   ulong ticket = 0;
   int pos = SelectOwnPosition(ticket);
   if(pos != 0)
   {
      g_exit = g_halted || (pos > 0 && close < exitLow) || (pos < 0 && close > exitHigh);
      int held = iBarShift(_Symbol, PERIOD_H4, (datetime)PositionGetInteger(POSITION_TIME), false);
      if(!g_exit && held >= 1)
      {
         double entry = PositionGetDouble(POSITION_PRICE_OPEN);
         if(pos > 0)
            g_newStop = MathMax(entry, HighestHigh(held, 1)) - InpStopAtr * g_atr;
         else
         {
            double spread = SymbolInfoDouble(_Symbol, SYMBOL_ASK) - SymbolInfoDouble(_Symbol, SYMBOL_BID);
            g_newStop = MathMin(entry, LowestLow(held, 1) + spread) + InpStopAtr * g_atr;
         }
      }
   }

   if(!g_halted && (pos == 0 || g_exit))
   {
      if(InpAllowLong && close > entryHigh && close > ma[0])
         g_entry = 1;
      else if(InpAllowShort && close < entryLow && close < ma[0])
         g_entry = -1;
   }
   return true;
}

//+------------------------------------------------------------------+
void TryExit()
{
   ulong ticket = 0;
   if(SelectOwnPosition(ticket) == 0)
   {
      g_exit = false;
      return;
   }
   g_trade.PositionClose(ticket);
   // Done only when the position is really gone; otherwise try again.
   if(SelectOwnPosition(ticket) == 0)
      g_exit = false;
   else
      g_retryAt = TimeCurrent() + 5;
}

//+------------------------------------------------------------------+
void TryTrail()
{
   ulong ticket = 0;
   int pos = SelectOwnPosition(ticket);
   if(pos == 0)
   {
      g_newStop = 0.0;
      return;
   }
   double bid     = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask     = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double current = PositionGetDouble(POSITION_SL);
   double stop    = RoundToTick(g_newStop);
   double gap     = (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;

   // The stop only ever moves in the position's favour.
   if(current > 0.0 && ((pos > 0 && stop <= current) || (pos < 0 && stop >= current)))
   {
      g_newStop = 0.0;
      return;
   }
   // Price is already past the new stop: leave now.
   if((pos > 0 && bid <= stop) || (pos < 0 && ask >= stop))
   {
      g_newStop = 0.0;
      g_exit    = true;
      TryExit();
      return;
   }
   // Too close for the broker to accept yet: try again shortly.
   if((pos > 0 && bid - stop < gap) || (pos < 0 && stop - ask < gap))
   {
      g_retryAt = TimeCurrent() + 5;
      return;
   }
   if(g_trade.PositionModify(ticket, stop, 0.0))
      g_newStop = 0.0;
   else
      g_retryAt = TimeCurrent() + 5;
}

//+------------------------------------------------------------------+
//| Lots that lose InpRiskPercent of the balance at the stop.        |
//| Returns 0 when even the smallest lot would risk too much.        |
//+------------------------------------------------------------------+
double CalcLots(const ENUM_ORDER_TYPE type, const double price, const double stop)
{
   double profit = 0.0;
   if(!OrderCalcProfit(type, _Symbol, 1.0, price, stop, profit) || profit >= 0.0)
      return 0.0;
   double lossPerLot = -profit;
   double capital    = MathMin(AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY));
   double lots       = capital * InpRiskPercent / 100.0 / lossPerLot;

   // Leverage cap. Value of one lot in account currency = loss per 1.0 of price x price.
   double valuePerLot = lossPerLot / MathAbs(price - stop) * price;
   lots = MathMin(lots, capital * InpMaxLeverage / valuePerLot);

   double margin = 0.0;
   if(!OrderCalcMargin(type, _Symbol, 1.0, price, margin))
      return 0.0;
   if(margin > 0.0)
      lots = MathMin(lots, 0.9 * AccountInfoDouble(ACCOUNT_MARGIN_FREE) / margin);

   double step   = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step <= 0.0)
      return 0.0;
   lots = MathMin(lots, maxLot);
   lots = NormalizeDouble(MathFloor(lots / step + 1e-9) * step, 8);
   return (lots < minLot) ? 0.0 : lots;
}

//+------------------------------------------------------------------+
void TryEntry()
{
   if(TimeCurrent() - g_bar > InpEntryMinutes * 60)
   {
      g_entry = 0;
      return;
   }
   ulong ticket = 0;
   if(SelectOwnPosition(ticket) != 0)
   {
      g_entry = 0;
      return;
   }
   if(ForeignNettingPosition())
   {
      Print("Entry skipped: another position on this symbol exists on a netting account.");
      g_entry = 0;
      return;
   }
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   if(bid <= 0.0 || ask <= 0.0 || ask - bid > InpMaxSpreadAtr * g_atr)
      return;   // wait for a normal spread within the entry window

   ENUM_ORDER_TYPE type = (g_entry > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double price = (g_entry > 0) ? ask : bid;
   double stop  = RoundToTick(price - g_entry * InpStopAtr * g_atr);
   double lots  = CalcLots(type, price, stop);
   if(lots <= 0.0)
   {
      Print("Entry skipped: the account is too small for the minimum lot at this risk setting.");
      g_entry = 0;
      return;
   }
   bool sent = (g_entry > 0) ? g_trade.Buy(lots, _Symbol, 0.0, stop, 0.0, "GoldSwing")
                             : g_trade.Sell(lots, _Symbol, 0.0, stop, 0.0, "GoldSwing");
   uint code = g_trade.ResultRetcode();
   if(sent && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_DONE_PARTIAL || code == TRADE_RETCODE_PLACED))
      g_entry = 0;
   else
   {
      PrintFormat("Entry failed, code %d. Will retry.", (int)code);
      g_retryAt = TimeCurrent() + 5;
   }
}

//+------------------------------------------------------------------+
int OnInit()
{
   if(!InpAnySymbol && StringFind(_Symbol, "XAU") < 0 && StringFind(_Symbol, "GOLD") < 0 && StringFind(_Symbol, "Gold") < 0)
   {
      Print("This bot is built for gold. Attach it to XAUUSD.");
      return INIT_PARAMETERS_INCORRECT;
   }
   if(InpRiskPercent <= 0.0 || InpRiskPercent > 5.0 || InpMaxLeverage <= 0.0 || InpEntryBars < 2 ||
      InpExitBars < 2 || InpExitBars > InpEntryBars || InpTrendDays < 2 || InpAtrBars < 2 || InpStopAtr <= 0.0)
   {
      Print("Invalid settings. Risk must be above 0 and at most 5 percent.");
      return INIT_PARAMETERS_INCORRECT;
   }
   g_maHandle  = iMA(_Symbol, PERIOD_D1, InpTrendDays, 0, MODE_SMA, PRICE_CLOSE);
   g_atrHandle = iATR(_Symbol, PERIOD_H4, InpAtrBars);
   if(g_maHandle == INVALID_HANDLE || g_atrHandle == INVALID_HANDLE)
      return INIT_FAILED;

   g_trade.SetExpertMagicNumber((ulong)InpMagic);
   g_trade.SetDeviationInPoints((ulong)InpSlippagePoints);
   g_trade.SetTypeFillingBySymbol(_Symbol);

   g_key = "GSB_" + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "_" + IntegerToString(InpMagic) + "_";
   if(InpResetHalt)
   {
      GlobalVariableDel(g_key + "halt");
      GlobalVariableDel(g_key + "peak");
   }
   g_halted = GlobalVariableCheck(g_key + "halt");
   if(g_halted)
      Print("Bot is halted by the drawdown limit. Set InpResetHalt to true once to resume.");
   g_bar = 0;
   return INIT_SUCCEEDED;
}

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
{
   IndicatorRelease(g_maHandle);
   IndicatorRelease(g_atrHandle);
}

//+------------------------------------------------------------------+
void OnTick()
{
   datetime bar = iTime(_Symbol, PERIOD_H4, 0);
   if(bar == 0)
      return;
   if(bar != g_bar)
   {
      if(!EvaluateBar())
         return;
      g_bar = bar;
   }
   if(TimeCurrent() < g_retryAt)
      return;
   if(g_exit)
      TryExit();
   else if(g_newStop > 0.0)
      TryTrail();
   if(g_entry != 0 && !g_exit)
      TryEntry();
}
//+------------------------------------------------------------------+
