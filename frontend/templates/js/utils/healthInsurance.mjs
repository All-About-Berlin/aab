import { bafog, healthInsurance, pflegeversicherung, taxes } from '/js/utils/constants.mjs';
import { isStudent, isSelfEmployed, isUnemployed, isEmployed, isMinijob, isMidijob } from '/js/utils/occupations.mjs';
import { roundCurrency } from '/js/utils/currency.mjs';

function getAdjustedMonthlyIncome(calculationYear, tariff, monthlyIncome){
	// Returns the income used to calculate the cost of public health insurance contributions.
	// This is used to enforce a minimum/maximum cost.
	// In some cases, different incomes can be used to measure the employee and employer's contributions.

	if(tariff === 'ksk'){
		// There is a minimum income for the KSK freelancer calculation: Mindestbeitragsberechnungsgrundlage
		// Set yearly here: https://www.kuenstlersozialkasse.de/service-und-medien/ksk-in-zahlen
		const adjustedIncome = Math.max(Math.min(healthInsurance.maxMonthlyIncome[calculationYear], monthlyIncome), healthInsurance.kskMinimumHealthInsuranceIncome[calculationYear]/12);
		return {
			personal: adjustedIncome,
			employer: adjustedIncome,
			total: adjustedIncome,
		}
	}
	else if(tariff === 'azubiFree'){
		// There is no minimum income for the Azubi calculation, but the Beitragsbemessungsgrenze applies
	}
	else if(tariff === 'midijob'){
		// With a midijob, the cost is based on a fictional income, calculated according to § 20 Abs. 2a SGB IV
		const factorF = healthInsurance.factorF[calculationYear];
		const maxMinijobIncome = taxes.maxMinijobIncome[calculationYear];
		const maxMidijobIncome = healthInsurance.maxMidijobIncome[calculationYear];
		const totalAdjustedIncome = (
			factorF * maxMinijobIncome
			+ (
				(maxMidijobIncome / (maxMidijobIncome - maxMinijobIncome))
				- (
					(maxMinijobIncome / (maxMidijobIncome - maxMinijobIncome))
					* factorF
				)
			) * (monthlyIncome - maxMinijobIncome)
		);
		const employeeAdjustedIncome = (
			(
				maxMidijobIncome
				/ (maxMidijobIncome - maxMinijobIncome)
			)
			* (monthlyIncome - maxMinijobIncome)
		);
		return {
			personal: employeeAdjustedIncome,
			employer: totalAdjustedIncome - employeeAdjustedIncome,
			total: totalAdjustedIncome,
		}

	}
	else if(tariff === 'student'){
		// Students pay a fixed amount based on the bafog.bedarfssatz
		return {
			personal: bafog.bedarfssatz[calculationYear],
			employer: bafog.bedarfssatz[calculationYear],
			total: bafog.bedarfssatz[calculationYear],
		}
	}

	const adjustedIncome = Math.min(
		healthInsurance.maxMonthlyIncome[calculationYear], // Beitragsbemessungsgrenze - If you earn more, your contributions stop going up
		Math.max(monthlyIncome, healthInsurance.minMonthlyIncome[calculationYear]) // If you earn less, your contributions stop going down
	);
	return {
		personal: adjustedIncome,
		employer: adjustedIncome,
		total: adjustedIncome,
	}
}

function gkvTariff(calculationYear, age, occupation, monthlyIncome, hoursWorkedPerWeek){
	// Choose the tariff used to calculate the cost of public health insurance
	let tariff = null;

	if(occupation === 'azubi') {
		// When the Azubi's pay is too low, the employer pays for everything - § 20 Abs. 3 SGB IV
		tariff = monthlyIncome <= healthInsurance.azubiFreibetrag[calculationYear] ? 'azubiFree' : 'azubi';
	}
	else if(isStudent(occupation) && age < 30) {
		tariff = 'student';

		if(!isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek)){
			tariff = isSelfEmployed(occupation) ? 'selfEmployed' : 'employee';
		}
	}
	else if(isSelfEmployed(occupation)) {
		tariff = 'selfEmployed';
	}
	else if(isUnemployed(occupation)) {
		tariff = 'selfPay';
	}
	else if(isEmployed('employee')) {
		tariff = 'employee';
	}

	if(tariff === 'employee'){
		if(isMinijob(calculationYear, occupation, monthlyIncome)) {
			tariff = 'selfPay';
		}
		else if(isMidijob(calculationYear, occupation, monthlyIncome)) {
			tariff = 'midijob';
		}
	}

	return tariff;
}

function gkvBaseContribution(calculationYear, tariff, monthlyIncome){
	// Calculate the base contribution for the employee and the employer
	// This is the main cost of public health insurance - usually 14% or 14.6% of one's income
	const adjustedMonthlyIncome = getAdjustedMonthlyIncome(calculationYear, tariff, monthlyIncome);

	const totalRate = {
		student: healthInsurance.studentRate[calculationYear],
		selfPay: healthInsurance.selfPayRate[calculationYear],
		selfEmployed: healthInsurance.selfPayRate[calculationYear],
		midijob: healthInsurance.defaultRate,
		employee: healthInsurance.defaultRate,
		azubi: healthInsurance.defaultRate,
		azubiFree: healthInsurance.defaultRate,
		ksk: healthInsurance.selfPayRate[calculationYear],
	}[tariff];

	const employerRate = {
		student: 0,
		selfPay: 0,
		selfEmployed: 0,
		midijob: totalRate / 2,
		employee: totalRate / 2,
		azubi: totalRate / 2,
		azubiFree: totalRate,
		ksk: totalRate / 2,
	}[tariff];

	const personalRate = totalRate - employerRate;

	return {
		totalRate,
		personalRate,
		employerRate,
		totalContribution: roundCurrency(totalRate * adjustedMonthlyIncome.total),
		personalContribution: roundCurrency(personalRate * adjustedMonthlyIncome.personal),
		employerContribution: roundCurrency(employerRate * adjustedMonthlyIncome.employer),
	}
}

function gkvPflegeversicherungRate(calculationYear, age, childrenCount){
	// Calculate the cost of Pflegeversicherung as a percentage of income
	if (age > pflegeversicherung.defaultRateMaxAge[calculationYear] && childrenCount === 0) {
		return pflegeversicherung.surchargeRate[calculationYear];
	}
	else if(childrenCount < pflegeversicherung.minimumChildCountForDiscount[calculationYear]){
		return pflegeversicherung.defaultRate[calculationYear];
	}
	else{
		return pflegeversicherung.defaultRate[calculationYear] - (
			pflegeversicherung.discountPerChild[calculationYear]
			* (
				Math.min(childrenCount, pflegeversicherung.maximumChildCountForDiscount[calculationYear])
				- pflegeversicherung.minimumChildCountForDiscount[calculationYear]
				+ 1
			)
		);
	}
}

function gkvPflegeversicherung(calculationYear, tariff, monthlyIncome, age, childrenCount){
	// Calculate the rate and cost of Pflegeversicherung for the employee and the employer
	const adjustedMonthlyIncome = getAdjustedMonthlyIncome(calculationYear, tariff, monthlyIncome);

	const totalRate = gkvPflegeversicherungRate(calculationYear, age, childrenCount);
	const employerRate = {
		student: 0,
		selfPay: 0,
		selfEmployed: 0,
		midijob: pflegeversicherung.employerRate[calculationYear],
		employee: pflegeversicherung.employerRate[calculationYear],
		azubi: pflegeversicherung.employerRate[calculationYear],
		azubiFree: totalRate,
		ksk: pflegeversicherung.employerRate[calculationYear],
	}[tariff];

	const personalRate = totalRate - employerRate;

	return {
		totalRate,
		personalRate,
		employerRate,
		totalContribution: roundCurrency(totalRate * adjustedMonthlyIncome.total),
		personalContribution: roundCurrency(personalRate * adjustedMonthlyIncome.personal),
		employerContribution: roundCurrency(employerRate * adjustedMonthlyIncome.employer),
	}
}

function gkvZusatzbeitrag(calculationYear, zusatzbeitragRate, tariff, monthlyIncome){
	// Calculate the health insurance Zusatzbeitrag for the employee and the employer
	const adjustedMonthlyIncome = getAdjustedMonthlyIncome(calculationYear, tariff, monthlyIncome);

	const employerRate = {
		student: 0,
		selfPay: 0,
		selfEmployed: 0,
		midijob: zusatzbeitragRate / 2,
		employee: zusatzbeitragRate / 2,
		azubi: zusatzbeitragRate / 2,
		ksk: zusatzbeitragRate / 2,
		azubiFree: zusatzbeitragRate,
	}[tariff];

	const personalRate = zusatzbeitragRate - employerRate;

	return {
		totalRate: zusatzbeitragRate,
		personalRate,
		employerRate,
		totalContribution: roundCurrency(zusatzbeitragRate * adjustedMonthlyIncome.total),
		personalContribution: roundCurrency(personalRate * adjustedMonthlyIncome.personal),
		employerContribution: roundCurrency(employerRate * adjustedMonthlyIncome.employer),
	};
}

export function kskOption(calculationYear, monthlyIncome, age, childrenCount){
	const baseContribution = gkvBaseContribution(calculationYear, 'ksk', monthlyIncome);
	const pflegeversicherung = gkvPflegeversicherung(calculationYear, 'ksk', monthlyIncome, age, childrenCount);
	const zusatzbeitrag = gkvZusatzbeitrag(calculationYear, healthInsurance.averageZusatzbeitrag[calculationYear], 'ksk', monthlyIncome);
	return {
		id: 'ksk',
		name: 'Künstlersozialkasse',
		tariff: 'employee',
		baseContribution,
		pflegeversicherung,
		zusatzbeitrag,
		total: {
			totalRate: baseContribution.totalRate + pflegeversicherung.totalRate + zusatzbeitrag.totalRate,
			employerRate: baseContribution.employerRate + pflegeversicherung.employerRate + zusatzbeitrag.employerRate,
			personalRate: baseContribution.personalRate + pflegeversicherung.personalRate + zusatzbeitrag.personalRate,
			totalContribution: roundCurrency(baseContribution.totalContribution + pflegeversicherung.totalContribution + zusatzbeitrag.totalContribution),
			employerContribution: roundCurrency(baseContribution.employerContribution + pflegeversicherung.employerContribution + zusatzbeitrag.employerContribution),
			personalContribution: roundCurrency(baseContribution.personalContribution + pflegeversicherung.personalContribution + zusatzbeitrag.personalContribution),
		}
	};
}

export function gkvOptions(calculationYear, {occupation, monthlyIncome, hoursWorkedPerWeek, age, childrenCount, customZusatzbeitrag}){
	const tariff = gkvTariff(calculationYear, age, occupation, monthlyIncome, hoursWorkedPerWeek);

	const baseContribution = gkvBaseContribution(calculationYear, tariff, monthlyIncome);
	const pflegeversicherung = gkvPflegeversicherung(calculationYear, tariff, monthlyIncome, age, childrenCount);

	const krankenkassen = Object.entries(healthInsurance.companies).map(([key, krankenkasse]) => (
		[key, { name: krankenkasse.name, zusatzbeitrag: krankenkasse.zusatzbeitrag[calculationYear] }]
	));

	// Add a custom health insurer with a user-defined Zusatzbeitrag
	if(customZusatzbeitrag){
		krankenkassen.push(['custom', {
			name: 'Other health insurer',
			zusatzbeitrag: customZusatzbeitrag,
		}]);
	}

	return krankenkassen.map(([krankenkasseKey, krankenkasse]) => {
		const zusatzbeitrag = gkvZusatzbeitrag(calculationYear, krankenkasse.zusatzbeitrag, tariff, monthlyIncome);

		return {
			id: krankenkasseKey,
			name: krankenkasse.name,
			tariff,
			baseContribution,
			pflegeversicherung,
			zusatzbeitrag,
			total: {
				totalRate: baseContribution.totalRate + pflegeversicherung.totalRate + zusatzbeitrag.totalRate,
				employerRate: baseContribution.employerRate + pflegeversicherung.employerRate + zusatzbeitrag.employerRate,
				personalRate: baseContribution.personalRate + pflegeversicherung.personalRate + zusatzbeitrag.personalRate,
				totalContribution: roundCurrency(baseContribution.totalContribution + pflegeversicherung.totalContribution + zusatzbeitrag.totalContribution),
				employerContribution: roundCurrency(baseContribution.employerContribution + pflegeversicherung.employerContribution + zusatzbeitrag.employerContribution),
				personalContribution: roundCurrency(baseContribution.personalContribution + pflegeversicherung.personalContribution + zusatzbeitrag.personalContribution),
			}
		};
	});
}

export function pkvOptions(calculationYear, {occupation, monthlyIncome, hoursWorkedPerWeek, age, childrenCount}) {
	if(!age){
		return [];
	}

	// Students get a different price
	const canHaveStudentTariff = isStudent(occupation) && isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek);

	// For PKV, the employer contribution capped at what they would pay for GKV (with an average Zusatzbeitrag)
	// The contribution could be 0, if the employer does not contribute to health insurance
	const maxEmployerContribution = gkvOptions(calculationYear, {
		customZusatzbeitrag: healthInsurance.averageZusatzbeitrag[calculationYear],
		age,
		childrenCount,
		hoursWorkedPerWeek,
		monthlyIncome,
		occupation,
	}).filter(o => o.id === 'custom')[0].total.employerContribution;

	age = Math.min(age, 99);

	return ['basic', 'premium'].map(planType => {
		let tariff = healthInsurance.private.tariffs[planType];

		// Pflegeversicherung can be 0 for children and retirees
		let pflegeversicherung = healthInsurance.private.pflegeversicherung[calculationYear][age] || 0;

		// Krankentagegeld is optional; leave it out for the basic plan, and for students
		// Krankentagegeld is not applicable to students and unemployed people
		const krankentagegeldPayoutPerDay = monthlyIncome / 30 * 0.7; // Desired payout; set to 70% of regular income like for public health insurance
		let krankentagegeld = krankentagegeldPayoutPerDay * (healthInsurance.private.krankentagegeld[calculationYear][age] || 0) / 10;
		if(planType === 'basic' || canHaveStudentTariff){
			krankentagegeld = 0;
		}

		// Do not apply the student tariff to children, even if the parent has it
		const costPerChild = tariff.baseContribution[calculationYear][10];

		const studentTariff = healthInsurance.private.tariffs[planType + 'Student'];
		if(canHaveStudentTariff && studentTariff.baseContribution[calculationYear][age]){
			tariff = studentTariff;
			pflegeversicherung = healthInsurance.private.pflegeversicherungStudent[calculationYear];
		};

		const baseContribution = tariff.baseContribution[calculationYear][age];
		const childrenCost = costPerChild * childrenCount;
		const totalContribution = baseContribution + krankentagegeld + pflegeversicherung + childrenCost;
		const employerContribution = Math.min(maxEmployerContribution, totalContribution / 2);

		return {
			id: planType,
			tariff: tariff.name,
			deductible: tariff.deductible,
			baseContribution,
			krankentagegeld,
			krankentagegeldPayoutPerDay,
			pflegeversicherung,
			total: {
				totalContribution,
				employerContribution,
				childrenCost,
				personalContribution: totalContribution - employerContribution,
			},
		};
	});
}

function expatOptions(calculationYear, childrenCount){
	return Object.entries(healthInsurance.expat[calculationYear]).map(([id, cost]) => {
		return {
			id: id,
			total: {
				personalContribution: cost * (childrenCount + 1),
				childrenCost: cost * childrenCount,
			}
		};
	});
}

function canHaveEHIC(hasEUPublicHealthInsurance, hasGermanPublicHealthInsurance, monthlyIncome){
	// EHIC is available if you are publicly insured in another EU country
	// It's invalidated as soon as you have an income, even if it's below the minijob threshold
	return (
		hasEUPublicHealthInsurance
		&& !hasGermanPublicHealthInsurance
		&& !monthlyIncome
	);
}

function _canHaveFamilienversicherung(calculationYear, occupation, monthlyIncome){
	// The max income you can have before you're disqualified from Familienversicherung
	// The threshold is different for minijobs - §8 SGB V
	const maxIncome = isEmployed(occupation) ? taxes.maxMinijobIncome[calculationYear] : healthInsurance.maxFamilienversicherungIncome[calculationYear];

	// Azubis can't use Familienversicherung - krankenkasse-vergleich-direkt.de/ratgeber/krankenversicherung-fuer-auszubildende.html
	return (
		occupation !== 'azubi'
		&& monthlyIncome <= maxIncome
	);
}

function canHaveFamilienversicherungFromSpouse(calculationYear, occupation, monthlyIncome, isMarried){
	// There is no age limit if getting FV from your spouse
	return (
		isMarried
		&& _canHaveFamilienversicherung(calculationYear, occupation, monthlyIncome)
	);
}

function canHaveFamilienversicherungFromParents(calculationYear, occupation, monthlyIncome, age){
	return _canHaveFamilienversicherung(calculationYear, occupation, monthlyIncome) && (
		age < 23
		|| (
			age < 25
			&& isStudent(occupation)
		)
	);
}

function canBePaidBySocialBenefits(calculationYear, occupation, monthlyIncome, isApplyingForFirstVisa){
	return (
		isUnemployed(occupation)
		&& monthlyIncome <= healthInsurance.maxFamilienversicherungIncome[calculationYear]
		&& !isApplyingForFirstVisa
	);
}

function isPflichtversichertAzubi(calculationYear, occupation, monthlyIncome){
	return (
		occupation === 'azubi'
		&& monthlyIncome > healthInsurance.azubiFreibetrag[calculationYear]
		&& monthlyIncome < healthInsurance.versicherungspflichtgrenze[calculationYear]
	);
}

function isHighPaidEmployee(calculationYear, occupation, monthlyIncome){
	// Those can choose private health insurance, but public is still forced to accept them at first
	return (
		isEmployed(occupation)
		&& monthlyIncome >= healthInsurance.versicherungspflichtgrenze[calculationYear]
	);
}

function isPflichtversichertEmployee(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age){
	return (
		isEmployed(occupation)
		&& !isMinijob(calculationYear, occupation, monthlyIncome)
		&& !isHighPaidEmployee(calculationYear, occupation, monthlyIncome)
		&& !isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek)
	);
}

function isPflichtversichert(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age){
	return (
		isPflichtversichertEmployee(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age)
		|| isPflichtversichertAzubi(calculationYear, occupation, monthlyIncome)
	);
}

function canHaveStudentTarif(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age){
	return (
		isStudent(occupation)
		&& age < 30
		&& isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek)
	)
}

function canHavePublicHealthInsurance(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age, hasEUPublicHealthInsurance){
	return (
		// If you had public health insurance in 2 of the last 5 years in the EU - §9 Abs. 1 S. 1 SGB V
		hasEUPublicHealthInsurance
		|| isPflichtversichert(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age)
		|| canHaveStudentTarif(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age)
		|| isHighPaidEmployee(calculationYear, occupation, monthlyIncome)
	);
}

function canHavePrivateHealthInsurance(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age){
	return (
		incomeIsEnoughForPrivate(calculationYear, occupation, monthlyIncome)
		&& (
			!isPflichtversichert(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age)
			|| isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek)
			|| isSelfEmployed(occupation)
			|| isUnemployed(occupation)
		)
	);
}

function incomeIsEnoughForPrivate(calculationYear, occupation, monthlyIncome){
	// Usually, private health insurers reject people making below a certain threshold.
	// Students are often exempt from that, so they can get insured on a low income.
	return (
		monthlyIncome > healthInsurance.minPrivateMonthlyIncome[calculationYear]
		|| isStudent(occupation)
	);
}

function canHaveExpatHealthInsurance(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age, hasGermanPublicHealthInsurance){
	// These people can, but don't have to get expat insurance

	// Anyone who is temporarily in Germany can use expat insurance.
	// But the insurer and the immigration office must also agree that you are temporarily here.
	// This is only checked when you make a claim or apply for a residence permit,

	// TODO: It does not work for people who have been in Germany for more than 5 years
	return (
		!hasGermanPublicHealthInsurance
		&& !isPflichtversichert(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age)
		&& !isHighPaidEmployee(calculationYear, occupation, monthlyIncome)
	);
}

function canHaveKSK(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek){
	// Künstlersozialkasse
	return (
		isSelfEmployed(occupation)
		&& (monthlyIncome * 12) >= healthInsurance.kskMinimumIncome[calculationYear]

		// The KSK only covers a student's health insurance if they work under 20 hours per week
		&& !(
			isStudent(occupation)
			&& hoursWorkedPerWeek > 20
		)
	);
}

export function isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek){
	// A Werkstudent keeps their student insurance even if their income is above the Familienversicherung threshold
	return (
		isStudent(occupation)

		// TODO: Unless it's an internship during studies
		&& hoursWorkedPerWeek <= 20

		// You can earn too much to be considered a student
		// https://www.haufe.de/personal/haufe-personal-office-platin/student-versicherungsrechtliche-bewertung-einer-selbsts-5-student-oder-selbststaendiger_idesk_PI42323_HI9693887.html
		&& monthlyIncome <= 0.75 * healthInsurance.maxNebenjobIncome[calculationYear]
	);
}

export function getHealthInsuranceOptions(calculationYear, {
	age,
	childrenCount,
	hasEUPublicHealthInsurance,
	hasGermanPublicHealthInsurance,
	hoursWorkedPerWeek,
	isApplyingForFirstVisa,
	isMarried,
	monthlyIncome,
	occupation,

	customZusatzbeitrag,
	sortByPrice,
}){
	const output = {
		flags: new Set(),
		asList: [],  // The order here matters
	};

	if(hasGermanPublicHealthInsurance){
		hasEUPublicHealthInsurance = true;
	}

	/***************************************************
	* Expat health insurance
	***************************************************/

	output.expat = {
		id: 'expat',
		name: 'Expat health insurance',
		eligible: false,
		description: '',
		options: [],
	}
	if(canHaveExpatHealthInsurance(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age, hasGermanPublicHealthInsurance)){
		output.flags.add('expat');
		output.expat.eligible = true;
		output.expat.options = expatOptions(calculationYear, childrenCount);
	}


	/***************************************************
	* Public health insurance
	***************************************************/

	output.public = {
		id: 'public',
		name: 'Public health insurance',
		eligible: false,
		description: '',
		options: [],
	}

	if(isStudent(occupation)){
		if(age >= 30) {
			output.flags.add('public-student-over-30');
		}
	}

	if(canHavePublicHealthInsurance(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age, hasEUPublicHealthInsurance)){
		output.flags.add('public');
		output.public.eligible = true;
		output.public.options = gkvOptions(calculationYear, {
			age,
			childrenCount,
			customZusatzbeitrag,
			hoursWorkedPerWeek,
			monthlyIncome,
			occupation,
		});

		const tariff = gkvTariff(calculationYear, age, occupation, monthlyIncome, hoursWorkedPerWeek);
		output.flags.add(`public-tariff-${tariff}`);

		if(isStudent(occupation)){
			if(!isWerkstudent(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek)){
				output.flags.add('public-not-werkstudent');
			}
		}

		if(monthlyIncome >= healthInsurance.maxMonthlyIncome[calculationYear]) {
			output.flags.add('public-max-contribution');
		}

		if((tariff === 'selfPay' || tariff === 'selfEmployed') && monthlyIncome <= healthInsurance.minMonthlyIncome[calculationYear]) {
			output.flags.add('public-min-contribution');
		}

		if(tariff !== 'student' && isMinijob(calculationYear, occupation, monthlyIncome)) {
			output.flags.add('public-minijob');
		}

		if(output.public.options[0].pflegeversicherung.totalRate === pflegeversicherung.surchargeRate[calculationYear]) {
			output.flags.add('public-pflegeversicherung-surcharge');
		}

		if(isApplyingForFirstVisa){
			// Expat health insurance is often needed as a gap insurance before public health insurance kicks in
			// EU citizens don't need this because of EHIC, but EU residents do
			output.flags.add('gap-insurance');
		}
	}

	/***************************************************
	* Private health insurance
	***************************************************/

	output.private = {
		id: 'private',
		name: 'Private health insurance',
		eligible: false,
		description: '',
		options: [],
	}

	if(canHavePrivateHealthInsurance(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek, age)){
		output.flags.add('private');
		output.private.eligible = true;
		output.private.options = pkvOptions(calculationYear, {
			age,
			childrenCount,
			hoursWorkedPerWeek,
			monthlyIncome,
			occupation,
		});
	}
	else if(!incomeIsEnoughForPrivate(calculationYear, occupation, monthlyIncome)){
		output.flags.add('private-income-too-low');
	}


	/***************************************************
	* Künstlersozialkasse
	***************************************************/

	output.other = {
		id: 'other',
		name: 'Other options',
		eligible: false,
		description: '',
		options: [],
	};

	if(canHaveKSK(calculationYear, occupation, monthlyIncome, hoursWorkedPerWeek)){
		output.other.options.push(kskOption(calculationYear, monthlyIncome, age, childrenCount));
		output.flags.add('ksk');
	};


	/***************************************************
	* Free options
	***************************************************/

	if(canHaveFamilienversicherungFromSpouse(calculationYear, occupation, monthlyIncome, isMarried)){
		output.flags.add('familienversicherung');
		output.flags.add('familienversicherung-spouse');
	}
	if(canHaveFamilienversicherungFromParents(calculationYear, occupation, monthlyIncome, age)){
		output.flags.add('familienversicherung');
		output.flags.add('familienversicherung-parents');
	}
	if(output.flags.has('familienversicherung')){  // Combined option for both Familienversicherung types
		output.other.options.push({ id: 'familienversicherung' });
		output.flags.add('free');
	}

	if(canBePaidBySocialBenefits(calculationYear, occupation, monthlyIncome, isApplyingForFirstVisa)){
		output.flags.add('social-benefits');
		output.flags.add('free');
		output.other.options.push({ id: 'social-benefits' });
	}

	if(canHaveEHIC(hasEUPublicHealthInsurance, hasGermanPublicHealthInsurance, monthlyIncome)){
		output.flags.add('ehic');
		output.flags.add('free');
		output.other.options.push({ id: 'ehic' });
	}

	if(output.other.options.length){
		output.other.eligible = true;
	}


	/***************************************************
	* Recommendations
	***************************************************/

	if(age >= 55){
		output.asList = [output.public, output.expat, output.private];
	}
	else if(isStudent(occupation)){
		if(output.flags.has('public-student-over-30')){
			// Public is more expensive for older students
			// Expat makes more sense. They can switch to public once they start working.
			output.asList = [output.expat, output.public, output.private];
		}
		else{
			// Public is the best option for students under 30
			output.asList = [output.public, output.expat, output.private];
		}
	}
	else if(isMinijob(calculationYear, occupation, monthlyIncome)){
		// Minijobbers can still have expat
		// Private usually refuses them
		output.asList = [output.public, output.expat, output.private];
	}
	else if(isUnemployed(occupation)){
		// Expat is cheaper for unemployed people
		output.asList = [output.expat, output.public, output.private];
	}
	else if(isSelfEmployed(occupation)){
		if(monthlyIncome * 12 > 60000){
			// Private makes sense from about €60000 per year
			output.asList = [output.private, output.public, output.expat];
		}
		else if(monthlyIncome > healthInsurance.minPrivateMonthlyIncome[calculationYear]){
			// Public makes sense for unstable businesses
			// Expat makes sense if non-EU
			output.asList = [output.public, output.private, output.expat];
		}
		else{
			// Expat makes sense for very low incomes
			output.asList = [output.expat, output.public, output.private];
		}
	}
	else if(output.flags.has('public-max-contribution') && age < 45 && childrenCount <= 2){
		// Prefer private for high-earning employees, unless they are old
		output.asList = [output.private, output.public, output.expat];
	}
	else{
		output.asList = [output.public, output.private, output.expat];
	}

	if(sortByPrice){
		output.public.options.sort((a, b) => a.total.personalContribution - b.total.personalContribution);
		output.private.options.sort((a, b) => a.total.personalContribution - b.total.personalContribution);
		output.expat.options.sort((a, b) => a.total.personalContribution - b.total.personalContribution);
		output.other.options.sort((a, b) => (a?.total?.personalContribution || 0) - (b?.total?.personalContribution || 0));
	}

	output.asList.push(output.other);
	output.asList = output.asList.filter(o => o.eligible);

	return output;
}