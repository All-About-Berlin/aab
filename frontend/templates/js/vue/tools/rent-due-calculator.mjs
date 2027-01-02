import Collapsible from '/js/vue/components/collapsible.mjs';
import Glossary from '/js/vue/components/glossary.mjs';
import { getNthWorkingDay, isoMonth } from '/js/utils/date.mjs';
import uniqueIdsMixin from '/js/vue/mixins/uniqueIds.mjs';

import metadata from '/js/vue/tools/rent-due-calculator.metadata.json' with { type: 'json' };

export default {
	components: {
		Collapsible,
		Glossary,
	},
	mixins: [uniqueIdsMixin],
	props: {
		static: Boolean
	},
	data() {
		return {
			metadata,
			inputMonth: '',  // YYYY-MM string
		};
	},
	mounted(){
		const nextMonth = new Date();
		nextMonth.setDate(1);
		nextMonth.setMonth(nextMonth.getMonth() + 1);
		this.inputMonth = isoMonth(nextMonth);
	},
	computed: {
		monthOptions(){
			const options = [];
			const start = new Date();
			start.setDate(1);
			start.setMonth(start.getMonth() - 6);
			for(let i = 0; i < 19; i++){
				const monthDate = new Date(start.getFullYear(), start.getMonth() + i, 1);
				options.push({
					value: isoMonth(monthDate),
					label: monthDate.toLocaleString('en-US', { month: 'long', year: 'numeric' }),
				});
			}
			return options;
		},
		rentDueDate(){
			if(!this.inputMonth.match(/^\d{4}-\d{2}$/)) return null;
			const [year, month] = this.inputMonth.split('-').map(n => parseInt(n, 10));
			return getNthWorkingDay(year, month - 1, 3, false);
		},
		formattedRentDueDeadline(){
			if(!this.rentDueDate) return '';
			const deadline = new Date(this.rentDueDate);
			deadline.setDate(deadline.getDate() + 1); // Displayed as "before rentDueDate + 1"
			return deadline.toLocaleDateString('en-US', { month: 'long', day: 'numeric' });
		},
	},
	template: `
		<collapsible
			:aria-label="metadata.label"
			:aria-description="metadata.description"
			class="rent-due-calculator"
			:static="static">

			<template v-slot:header>Rent due date calculator</template>
			<div class="form-group show-errors">
				<label :for="uid('month')">Rent period</label>
				<select :id="uid('month')" v-model="inputMonth">
					<option v-for="option in monthOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
				</select>
			</div>
			<template v-if="formattedRentDueDeadline">
				<hr>
				Your rent is due <strong>before {{ formattedRentDueDeadline }}</strong>. You must send the money to your landlord before that date.
			</template>
		</collapsible>
	`,
}
