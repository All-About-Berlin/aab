import Glossary from '/js/vue/components/glossary.mjs';
import Price from '/js/vue/components/price.mjs';
import Tabs from '/js/vue/components/tabs.mjs';
import { healthInsurance } from '/js/utils/constants.mjs';
import { getHealthInsuranceOptions } from '/js/utils/healthInsurance.mjs';
import metadata from '/js/vue/tools/health-insurance-price-table.metadata.json' with { type: 'json' };

const studentAge = 22;
const employeeAge = 30;
const freelancerAge = 25;

function round5(n) {
	return Math.round(n / 5) * 5;
}

function priceRange(minOpts, maxOpts = minOpts) {
	if (!minOpts.length) return null;

	const from = round5(minOpts[0].total.personalContribution);
	const to = round5(maxOpts.at(-1).total.personalContribution);
	return { from, to };
}

function getOptions(calculationYear, params) {
	return getHealthInsuranceOptions(calculationYear, {
		childrenCount: 0,
		sortByPrice: true,
		...params
	});
}

function expat(calculationYear) {
	const opts = getOptions(calculationYear, {
		occupation: 'unemployed',
		age: studentAge,
	});
	return {
		from: opts.expat.options[0].total.personalContribution,
	};
}

function publicStudent(calculationYear) {
	const min = getOptions(calculationYear, {
		age: 20,
		hoursWorkedPerWeek: 0,
		monthlyIncome: 0,
		occupation: 'studentUnemployed'
	});
	const max = getOptions(calculationYear, {
		age: 28,
		hoursWorkedPerWeek: 0,
		monthlyIncome: 0,
		occupation: 'studentUnemployed'
	});
	return priceRange(min.public.options, max.public.options);
}

function publicEmployee(calculationYear) {
	const min = getOptions(calculationYear, {
		occupation: 'employee',
		age: 20,
		monthlyIncome: healthInsurance.maxMidijobIncome[calculationYear] + 1,
		occupation: 'employee'
	});
	const max = getOptions(calculationYear, {
		occupation: 'employee',
		age: 50,
		monthlyIncome: healthInsurance.maxMonthlyIncome[calculationYear],
	});
	return priceRange(min.public.options, max.public.options);
}

function publicFreelancer(calculationYear) {
	const min = getOptions(calculationYear, {
		occupation: 'selfEmployed',
		hoursWorkedPerWeek: 40,
		monthlyIncome: healthInsurance.minMonthlyIncome[calculationYear],
		hasGermanPublicHealthInsurance: true, // Required to access GKV as freelancer
	});
	const max = getOptions(calculationYear, {
		occupation: 'selfEmployed',
		hoursWorkedPerWeek: 40,
		monthlyIncome: healthInsurance.maxMonthlyIncome[calculationYear],
		hasGermanPublicHealthInsurance: true, // Required to access GKV as freelancer
	});
	return priceRange(min.public.options, max.public.options);
}

function privateStudent(calculationYear) {
	const min = getOptions(calculationYear, {
		age: 20,
		hoursWorkedPerWeek: 0,
		monthlyIncome: 0,
		occupation: 'studentUnemployed'
	});
	const max = getOptions(calculationYear, {
		age: 28,
		hoursWorkedPerWeek: 0,
		monthlyIncome: 0,
		occupation: 'studentUnemployed'
	});
	return priceRange(min.private.options, max.private.options);
}

function privateEmployee(calculationYear) {
	const opts = getOptions(calculationYear, {
		occupation: 'employee',
		age: employeeAge,
		monthlyIncome: healthInsurance.versicherungspflichtgrenze[calculationYear],
	});
	return priceRange(opts.private.options);
}

function privateFreelancer(calculationYear) {
	const opts = getOptions(calculationYear, {
		age: 35,
		hoursWorkedPerWeek: 40,
		monthlyIncome: healthInsurance.maxMonthlyIncome[calculationYear],
		occupation: 'selfEmployed'
	});
	return priceRange(opts.private.options);
}

export default {
	components: {
		Glossary,
		Price,
		Tabs,
	},
	data() {
		return {
			metadata,
			occupation: 'employee',
			calculationYear: (new Date()).getFullYear(),
		};
	},
	computed: {
		occupationTabs() {
			return [
				{ value: 'employee',   label: 'Employee'   },
				{ value: 'student',    label: 'Student'    },
				{ value: 'freelancer', label: 'Freelancer' },
			];
		},
		priceMatrix() {
			return {
				expat: {
					student:    expat(this.calculationYear),
					employee:   expat(this.calculationYear),
					freelancer: expat(this.calculationYear),
				},
				public: {
					student:    publicStudent(this.calculationYear),
					employee:   publicEmployee(this.calculationYear),
					freelancer: publicFreelancer(this.calculationYear),
				},
				private: {
					student:    privateStudent(this.calculationYear),
					employee:   privateEmployee(this.calculationYear),
					freelancer: privateFreelancer(this.calculationYear),
				},
			};
		},
	},
	template: `
		<div class="health-insurance-price-table glossary-links"
			:aria-label="metadata.label"
			:aria-description="metadata.description">
			<tabs v-model="occupation" :options="occupationTabs"></tabs>
			<h2>Our prices</h2>
			<div class="three-columns">
				<div>
					<h3><glossary term="Expat health insurance">Expat</glossary></h3>
					<p v-if="occupation === 'employee'">Basic coverage until you start working.</p>
					<p v-else>Basic coverage for your first visa application.</p>
					<price v-if="priceMatrix.expat[occupation]" v-bind="priceMatrix.expat[occupation]" per-month></price>
					<span class="price" v-else><small>Not available</small></span>
				</div>
				<div>
					<h3><glossary term="gesetzliche Krankenversicherung">Public</glossary></h3>
					<p>Simple, reliable long-term health insurance.</p>
					<price v-if="priceMatrix.public[occupation]" v-bind="priceMatrix.public[occupation]" per-month></price>
					<span class="price" v-else><small>Not available</small></span>
				</div>
				<div>
					<h3><glossary term="private Krankenversicherung">Private</glossary></h3>
					<p>Custom long-term coverage, faster doctor appointments.</p>
					<price v-if="priceMatrix.private[occupation]" v-bind="priceMatrix.private[occupation]" per-month></price>
					<span class="price" v-else><small>Not available</small></span>
				</div>
			</div>
		</div>
	`,
};
