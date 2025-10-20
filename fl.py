from flask import Flask, request, jsonify
from flask_cors import CORS
import xpress as xp
import traceback

app = Flask(__name__)
CORS(app)

# Initialize Xpress to suppress license warning on first run.
# This avoids the need for a specific license file path for the community edition.
try:
    xp.init(None) 
    print("✅ FICO Xpress Optimizer initialized successfully.")
except Exception as e:
    print(f"⚠️ Xpress initialization warning: {e}")
    # Continue even if there's a non-critical initialization issue.
    pass 

@app.route('/solve', methods=['POST'])
def solve_problem():
    """
    Handles solving Linear (LP) and Mixed-Integer (MIP) programming problems.
    Big M problems are solved as standard MIPs by correctly formulating them on the frontend.
    """
    try:
        data = request.json
        
        # Extract problem data from the request payload
        num_vars = data['numVars']
        num_constraints = data['numConstraints']
        obj_coefs = data['objCoefs']
        constraints_data = data['constraints']
        is_max = data['isMax']
        problem_type = data['problemType']  # 'lp' or 'mip'
        var_types = data.get('varTypes', ['continuous'] * num_vars)
        
        # Create a new Xpress optimization problem
        prob = xp.problem("WebAppSolverProblem")
        
        # --- Define Variables ---
        variables = []
        for i in range(num_vars):
            var_type = var_types[i]
            if var_type == 'binary':
                var = xp.var(name=f'x{i+1}', vartype=xp.binary)
            elif var_type == 'integer':
                var = xp.var(name=f'x{i+1}', vartype=xp.integer, lb=0)
            else: # 'continuous'
                var = xp.var(name=f'x{i+1}', lb=0)
            variables.append(var)
        
        prob.addVariable(*variables)
        
        # --- Set Objective Function ---
        objective_expression = xp.Sum(obj_coefs[i] * variables[i] for i in range(num_vars))
        prob.setObjective(objective_expression, sense=xp.maximize if is_max else xp.minimize)
        
        # --- Add Constraints ---
        for i, const_data in enumerate(constraints_data):
            lhs_expression = xp.Sum(const_data['coefs'][j] * variables[j] for j in range(num_vars))
            
            if const_data['type'] == '<=':
                constraint = lhs_expression <= const_data['rhs']
            elif const_data['type'] == '>=':
                constraint = lhs_expression >= const_data['rhs']
            else:  # '=='
                constraint = lhs_expression == const_data['rhs']
            
            prob.addConstraint(constraint)
        
        prob.controls.outputlog = 0
        prob.solve()
        
        status_string = prob.getProbStatusString()
        is_optimal = "optimal" in status_string
        is_feasible = is_optimal or "solution" in status_string

        result = {
            'status': status_string,
            'feasible': is_feasible,
            'problemType': problem_type
        }
        
        if is_feasible:
            result['objValue'] = prob.getObjVal()
            solution_values = prob.getSolution()
            result['solution'] = solution_values
            
            result['reducedCosts'] = [0] * num_vars
            result['dualValues'] = [0] * num_constraints
            result['objRanges'] = []
            result['rhsRanges'] = []

            result['lhsValues'] = [
                sum(const['coefs'][j] * solution_values[j] for j in range(num_vars))
                for const in constraints_data
            ]
            
            # --- CLEAR SLACK/SURPLUS ANALYSIS ---
            # Determine status (Slack, Surplus, Binding) and value for each constraint.
            constraint_analysis = []
            tolerance = 1e-9 # Tolerance for floating-point comparisons
            for i, const in enumerate(constraints_data):
                lhs_val = result['lhsValues'][i]
                rhs_val = const['rhs']
                const_type = const['type']
                analysis = {'type': 'Binding', 'value': 0}

                if const_type == '<=':
                    slack_val = rhs_val - lhs_val
                    if slack_val > tolerance:
                        analysis['type'] = 'Slack'
                        analysis['value'] = slack_val
                elif const_type == '>=':
                    surplus_val = lhs_val - rhs_val
                    if surplus_val > tolerance:
                        analysis['type'] = 'Surplus'
                        analysis['value'] = surplus_val
                
                constraint_analysis.append(analysis)
            result['constraintAnalysis'] = constraint_analysis


            if problem_type == 'lp':
                try:
                    result['reducedCosts'] = prob.getRCost()
                    result['dualValues'] = prob.getDual()
                    
                    obj_low_bounds, obj_up_bounds = [], []
                    prob.objsa(list(range(num_vars)), obj_low_bounds, obj_up_bounds)
                    result['objRanges'] = [{
                        'lower': low, 'upper': up, 'current': obj_coefs[i]
                    } for i, (low, up) in enumerate(zip(obj_low_bounds, obj_up_bounds))]

                    rhs_low_bounds, rhs_up_bounds = [], []
                    prob.rhssa(list(range(num_constraints)), rhs_low_bounds, rhs_up_bounds)
                    result['rhsRanges'] = [{
                        'lower': low, 'upper': up, 'current': constraints_data[i]['rhs']
                    } for i, (low, up) in enumerate(zip(rhs_low_bounds, rhs_up_bounds))]

                except Exception as sa_error:
                    print(f"Warning: Could not perform sensitivity analysis: {sa_error}")
        
        return jsonify(result)
    
    except Exception as e:
        print("An error occurred during the solving process:")
        print(traceback.format_exc())
        return jsonify({
            'status': 'error',
            'message': f"An internal error occurred: {e}",
            'feasible': False
        }), 500

@app.route('/health', methods=['GET'])
def health():
    """A simple health check endpoint to confirm the server is running."""
    return jsonify({'status': 'running', 'solver': 'Xpress'})

if __name__ == '__main__':
    print("=" * 60)
    print("🚀 Xpress LP/MIP Solver Backend Server Starting...")
    print("=" * 60)
    print("✓ This server can solve:")
    print("  - Linear Problems (LP)")
    print("  - Mixed-Integer Problems (MIP)")
    print("  - Binary & Integer Problems")
    print("  - Problems formulated with the Big M method")
    print("=" * 60)
    print("✓ Server running on http://localhost:5000")
    print("✓ Open the index.html file in your browser to use the interface.")
    print("=" * 60)
    app.run(debug=True, port=5000)

