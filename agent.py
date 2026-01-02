import requests
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import json
import time
from typing import Dict, Tuple

class SolarSmartAgent:
    """
    Grid-Tie Balancing Agent for household solar-plus-storage systems.
    Makes intelligent decisions about selling to grid vs charging battery.
    """
    
    def __init__(self, weather_api_key: str, grid_api_key: str):
        self.weather_api_key = weather_api_key
        self.grid_api_key = grid_api_key
        self.decision_history = []
        self.battery_capacity = 13.5  # kWh (e.g., Tesla Powerwall)
        self.battery_charge = 6.75  # kWh (50% initial charge)
        self.min_battery_reserve = 2.0  # kWh (safety reserve)
        
    def get_weather_data(self, location: str) -> Dict:
        """Fetch weather forecast from API"""
        try:
            # Example using OpenWeatherMap API
            url = f"https://api.openweathermap.org/data/2.5/forecast"
            params = {
                'q': location,
                'appid': self.weather_api_key,
                'units': 'metric'
            }
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            # Extract relevant weather info
            current = data['list'][0]
            return {
                'cloud_cover': current.get('clouds', {}).get('all', 0),
                'temperature': current['main']['temp'],
                'description': current['weather'][0]['description'],
                'forecast_hours': len(data['list'])
            }
        except Exception as e:
            print(f"Weather API error: {e}")
            # Return default values on error
            return {
                'cloud_cover': 50,
                'temperature': 25,
                'description': 'partly cloudy',
                'forecast_hours': 24
            }
    
    def get_solar_generation(self, weather_data: Dict) -> float:
        """Calculate current solar generation based on weather"""
        # Simplified solar generation model
        base_generation = 5.0  # kW peak capacity
        cloud_factor = 1 - (weather_data['cloud_cover'] / 100) * 0.7
        time_factor = self._get_time_of_day_factor()
        
        current_generation = base_generation * cloud_factor * time_factor
        return max(0, current_generation)
    
    def _get_time_of_day_factor(self) -> float:
        """Calculate solar generation factor based on time of day"""
        hour = datetime.now().hour
        # Peak generation between 10 AM - 2 PM
        if 10 <= hour <= 14:
            return 1.0
        elif 8 <= hour < 10 or 14 < hour <= 16:
            return 0.7
        elif 6 <= hour < 8 or 16 < hour <= 18:
            return 0.3
        else:
            return 0.0
    
    def get_current_load(self) -> float:
        """Simulate household electricity consumption"""
        hour = datetime.now().hour
        # Typical household load patterns
        if 6 <= hour < 9:  # Morning peak
            return np.random.uniform(2.5, 4.0)
        elif 9 <= hour < 17:  # Daytime
            return np.random.uniform(1.0, 2.0)
        elif 17 <= hour < 22:  # Evening peak
            return np.random.uniform(3.0, 5.0)
        else:  # Night
            return np.random.uniform(0.5, 1.5)
    
    def get_grid_pricing(self) -> Dict:
        """Fetch current grid electricity pricing"""
        # Simulate time-of-use pricing
        hour = datetime.now().hour
        
        if 16 <= hour < 21:  # Peak hours
            buy_price = 0.35  # $/kWh
            sell_price = 0.25  # $/kWh
        elif 9 <= hour < 16 or 21 <= hour < 22:  # Mid-peak
            buy_price = 0.20
            sell_price = 0.15
        else:  # Off-peak
            buy_price = 0.12
            sell_price = 0.08
        
        return {
            'buy_price': buy_price,
            'sell_price': sell_price,
            'is_peak': 16 <= hour < 21
        }
    
    def calculate_energy_balance(self, solar_gen: float, load: float) -> float:
        """Calculate net energy (positive = surplus, negative = deficit)"""
        return solar_gen - load
    
    def make_decision(self, solar_gen: float, load: float, 
                     pricing: Dict, weather: Dict) -> Dict:
        """
        AI Agent Decision Engine
        Decides: sell to grid, charge battery, draw from grid, or use battery
        """
        energy_balance = self.calculate_energy_balance(solar_gen, load)
        decision = {
            'timestamp': datetime.now().isoformat(),
            'solar_generation': solar_gen,
            'load': load,
            'battery_charge': self.battery_charge,
            'energy_balance': energy_balance,
            'grid_pricing': pricing
        }
        
        # Decision Logic
        if energy_balance > 0:  # Surplus energy
            surplus = energy_balance
            
            if pricing['is_peak'] and pricing['sell_price'] > 0.20:
                # High grid prices - sell to grid
                decision['action'] = 'SELL_TO_GRID'
                decision['amount'] = surplus
                decision['revenue'] = surplus * pricing['sell_price']
                decision['reason'] = 'Peak pricing - maximizing revenue'
                
            elif self.battery_charge < (self.battery_capacity * 0.9):
                # Battery not full - charge it
                charge_amount = min(surplus, 
                                  self.battery_capacity - self.battery_charge)
                decision['action'] = 'CHARGE_BATTERY'
                decision['amount'] = charge_amount
                decision['revenue'] = 0
                decision['reason'] = 'Storing energy for later use'
                self.battery_charge += charge_amount
                
                # Sell any remaining surplus
                remaining = surplus - charge_amount
                if remaining > 0.1:
                    decision['secondary_action'] = 'SELL_TO_GRID'
                    decision['secondary_amount'] = remaining
                    decision['revenue'] = remaining * pricing['sell_price']
            else:
                # Battery full - sell everything
                decision['action'] = 'SELL_TO_GRID'
                decision['amount'] = surplus
                decision['revenue'] = surplus * pricing['sell_price']
                decision['reason'] = 'Battery full - selling surplus'
        
        else:  # Energy deficit
            deficit = abs(energy_balance)
            
            if self.battery_charge > self.min_battery_reserve + deficit:
                # Battery has enough - use battery
                decision['action'] = 'USE_BATTERY'
                decision['amount'] = deficit
                decision['cost'] = 0
                decision['reason'] = 'Using stored solar energy'
                self.battery_charge -= deficit
                
            elif self.battery_charge > self.min_battery_reserve:
                # Use partial battery, draw remaining from grid
                battery_available = self.battery_charge - self.min_battery_reserve
                grid_needed = deficit - battery_available
                
                decision['action'] = 'USE_BATTERY'
                decision['amount'] = battery_available
                decision['secondary_action'] = 'DRAW_FROM_GRID'
                decision['secondary_amount'] = grid_needed
                decision['cost'] = grid_needed * pricing['buy_price']
                decision['reason'] = 'Battery low - supplementing with grid'
                self.battery_charge -= battery_available
                
            else:
                # Battery at reserve - draw from grid
                decision['action'] = 'DRAW_FROM_GRID'
                decision['amount'] = deficit
                decision['cost'] = deficit * pricing['buy_price']
                decision['reason'] = 'Battery at minimum reserve'
        
        return decision
    
    def execute_action(self, decision: Dict) -> bool:
        """Execute the decided action (simulate hardware control)"""
        print(f"\n{'='*60}")
        print(f"DECISION at {decision['timestamp']}")
        print(f"{'='*60}")
        print(f"Solar Generation: {decision['solar_generation']:.2f} kW")
        print(f"Household Load: {decision['load']:.2f} kW")
        print(f"Energy Balance: {decision['energy_balance']:+.2f} kW")
        print(f"Battery Charge: {decision['battery_charge']:.2f} / {self.battery_capacity} kWh")
        print(f"\nACTION: {decision['action']}")
        print(f"Amount: {decision['amount']:.2f} kW")
        print(f"Reason: {decision['reason']}")
        
        if 'revenue' in decision:
            print(f"Revenue: ${decision['revenue']:.2f}")
        if 'cost' in decision:
            print(f"Cost: ${decision['cost']:.2f}")
        
        if 'secondary_action' in decision:
            print(f"\nSECONDARY ACTION: {decision['secondary_action']}")
            print(f"Amount: {decision['secondary_amount']:.2f} kW")
        
        # Log decision
        self.decision_history.append(decision)
        return True
    
    def run_monitoring_cycle(self, location: str):
        """Run one complete monitoring and decision cycle"""
        # Step 1: Collect data
        weather_data = self.get_weather_data(location)
        solar_gen = self.get_solar_generation(weather_data)
        load = self.get_current_load()
        pricing = self.get_grid_pricing()
        
        # Step 2: Make decision
        decision = self.make_decision(solar_gen, load, pricing, weather_data)
        
        # Step 3: Execute action
        self.execute_action(decision)
        
        return decision
    
    def save_historical_data(self, filename: str = 'solarsmart_history.json'):
        """Save decision history to file for ML training"""
        with open(filename, 'w') as f:
            json.dump(self.decision_history, f, indent=2)
        print(f"\nHistorical data saved to {filename}")
    
    def get_daily_summary(self) -> Dict:
        """Generate summary statistics for the day"""
        if not self.decision_history:
            return {}
        
        total_revenue = sum(d.get('revenue', 0) for d in self.decision_history)
        total_cost = sum(d.get('cost', 0) for d in self.decision_history)
        net_savings = total_revenue - total_cost
        
        actions = [d['action'] for d in self.decision_history]
        
        return {
            'total_decisions': len(self.decision_history),
            'total_revenue': total_revenue,
            'total_cost': total_cost,
            'net_savings': net_savings,
            'actions_breakdown': {
                'sell_to_grid': actions.count('SELL_TO_GRID'),
                'charge_battery': actions.count('CHARGE_BATTERY'),
                'use_battery': actions.count('USE_BATTERY'),
                'draw_from_grid': actions.count('DRAW_FROM_GRID')
            },
            'final_battery_charge': self.battery_charge
        }


def main():
    """Main execution function"""
    # Initialize agent (replace with actual API keys)
    agent = SolarSmartAgent(
        weather_api_key='YOUR_WEATHER_API_KEY',
        grid_api_key='YOUR_GRID_API_KEY'
    )
    
    location = 'San Francisco'
    
    print("SolarSmart Grid-Tie Balancing Agent")
    print("Starting monitoring...")
    
    # Run multiple cycles (simulate hourly monitoring for a day)
    cycles = 5  # Change to 24 for full day simulation
    
    for i in range(cycles):
        print(f"\n\nCycle {i+1}/{cycles}")
        agent.run_monitoring_cycle(location)
        time.sleep(2)  # Wait 2 seconds between cycles (change to 3600 for hourly)
    
    # Generate summary
    print("\n\n" + "="*60)
    print("DAILY SUMMARY")
    print("="*60)
    summary = agent.get_daily_summary()
    print(f"Total Decisions Made: {summary['total_decisions']}")
    print(f"Total Revenue: ${summary['total_revenue']:.2f}")
    print(f"Total Cost: ${summary['total_cost']:.2f}")
    print(f"Net Savings: ${summary['net_savings']:.2f}")
    print(f"\nActions Breakdown:")
    for action, count in summary['actions_breakdown'].items():
        print(f"  {action}: {count}")
    print(f"\nFinal Battery Charge: {summary['final_battery_charge']:.2f} kWh")
    
    # Save historical data
    agent.save_historical_data()


if __name__ == "__main__":
    main()